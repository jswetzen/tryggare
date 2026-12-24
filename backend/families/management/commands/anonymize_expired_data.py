"""
GDPR retention command.

Anonymises PII on families that have been inactive (see
``families.retention.last_activity``) for longer than ``DATA_RETENTION_DAYS``.
PII is scrubbed in place — rows, timestamps and foreign keys are kept so
attendance/safeguarding aggregates stay intact. Families with an active
(not-checked-out) check-in, or with a ticket or a registration that is not
cancelled for an event that has not ended, are never touched.

This runs automatically once a day at 03:00 via an in-app scheduler (see
``families.apps.FamiliesConfig.ready()`` / ``families.tasks.run_scheduled_retention``),
so no operator-configured cron is required. It can still be invoked manually,
e.g. for an out-of-band run or to pass ``--dry-run``/``--days`` overrides:

    cd /app/backend && python manage.py anonymize_expired_data --dry-run

Use ``--dry-run`` first to see what would be affected.
"""

import logging
from collections import Counter
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from checkins.models import AuditLog
from families.dsar import scrub_family, scrub_family_audit_logs
from families.models import Family
from families.retention import RECENT_ACTIVITY, kept_because
from imports.services import strip_import_runs

logger = logging.getLogger(__name__)


class Command(BaseCommand):
    help = (
        "Anonymize PII on families inactive longer than DATA_RETENTION_DAYS "
        "(GDPR retention). Use --dry-run to preview."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be anonymized without writing anything.",
        )
        parser.add_argument(
            "--days",
            type=int,
            default=None,
            help="Override DATA_RETENTION_DAYS for this run.",
        )
        parser.add_argument(
            "--include-audit-logs",
            action="store_true",
            help=(
                "Also delete AuditLog rows older than AUDIT_LOG_RETENTION_DAYS "
                "(audit logs otherwise grow indefinitely)."
            ),
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]
        days = (
            options["days"]
            if options["days"] is not None
            else settings.DATA_RETENTION_DAYS
        )
        now = timezone.now()
        cutoff = now - timedelta(days=days)

        # A cheap first cut in SQL; kept_because() then decides per family.
        remaining = Family.objects.filter(anonymized_at__isnull=True)
        candidate_ids = list(
            remaining.filter(
                Q(last_participation_date__lt=cutoff)
                | Q(last_participation_date__isnull=True, created_at__lt=cutoff)
            ).values_list("pk", flat=True)
        )
        kept = Counter({RECENT_ACTIVITY: remaining.count() - len(candidate_ids)})
        family_count = never_checked_in = child_count = audit_logs_scrubbed = failed = 0

        for family_id in candidate_ids:
            try:
                with transaction.atomic():
                    family = (
                        Family.objects.select_for_update()
                        .filter(pk=family_id, anonymized_at__isnull=True)
                        .first()
                    )
                    if family is None:
                        continue
                    # Locking the members too holds off a ticket or check-in
                    # being added to one of them while we look and scrub.
                    list(family.attendees.select_for_update())
                    reason = kept_because(family, cutoff=cutoff, now=now)
                    if reason:
                        kept[reason] += 1
                        continue
                    children = family.children.count()
                    if not dry_run:
                        scrub_family(family, when=now)
                        audit_logs_scrubbed += scrub_family_audit_logs(family)
            except Exception:
                # One bad family must not keep the rest from being handled.
                logger.exception("Retention failed for family %s", family_id)
                failed += 1
                continue
            family_count += 1
            never_checked_in += family.last_participation_date is None
            child_count += children

        import_cutoff = now - timedelta(days=settings.IMPORT_RUN_RETENTION_DAYS)
        import_runs_stripped = strip_import_runs(import_cutoff, dry_run=dry_run)

        if dry_run:
            self.stdout.write(
                self.style.WARNING(
                    f"[dry-run] Would anonymize {family_count} families "
                    f"(inactive before {cutoff.date()}, {child_count} children): "
                    f"{family_count - never_checked_in} checked in before, "
                    f"{never_checked_in} never checked in."
                )
            )
            for reason, count in sorted(kept.items()):
                self.stdout.write(f"[dry-run] Kept, {reason}: {count}")
            if failed:
                self.stdout.write(f"[dry-run] Could not be checked: {failed}")
            self.stdout.write(
                self.style.WARNING(
                    f"[dry-run] Would strip the source data and names from "
                    f"{import_runs_stripped} import runs older than "
                    f"{import_cutoff.date()}."
                )
            )
            if options["include_audit_logs"]:
                audit_cutoff = now - timedelta(days=settings.AUDIT_LOG_RETENTION_DAYS)
                audit_count = AuditLog.objects.filter(
                    timestamp__lt=audit_cutoff
                ).count()
                self.stdout.write(
                    self.style.WARNING(
                        f"[dry-run] Would delete {audit_count} audit logs "
                        f"older than {audit_cutoff.date()}."
                    )
                )
            return

        audit_logs_deleted = 0
        with transaction.atomic():
            if options["include_audit_logs"]:
                audit_cutoff = now - timedelta(days=settings.AUDIT_LOG_RETENTION_DAYS)
                audit_logs_deleted, _ = AuditLog.objects.filter(
                    timestamp__lt=audit_cutoff
                ).delete()

            # Record the batch operation itself (system action, no user).
            AuditLog.objects.create(
                user=None,
                action="anonymize_retention",
                entity_type="Family",
                entity_id="batch",
                details={
                    "families_anonymized": family_count,
                    "children_anonymized": child_count,
                    "families_kept": dict(kept),
                    "families_failed": failed,
                    "audit_logs_scrubbed": audit_logs_scrubbed,
                    "audit_logs_deleted": audit_logs_deleted,
                    "import_runs_stripped": import_runs_stripped,
                    "cutoff": cutoff.isoformat(),
                    "retention_days": days,
                },
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Anonymized {family_count} families ({child_count} children), "
                f"scrubbed {audit_logs_scrubbed} audit logs, "
                f"deleted {audit_logs_deleted} expired audit logs, "
                f"stripped {import_runs_stripped} import runs."
            )
        )
