"""
One-off clean-up of families anonymised before the scrub covered everything.

Earlier versions left the registration contact address, parents' health notes,
external ticket codes and some audit-log names behind. This scrubs those
families again. It cannot be undone, so it only reports unless ``--apply`` is
given, and it never runs by itself:

    python manage.py rescrub_anonymized_families            # report
    python manage.py rescrub_anonymized_families --apply

A family that has come back into use since is skipped and listed for staff.
"""

from collections import Counter

from django.core.management.base import BaseCommand
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from checkins.models import AuditLog
from events.models import EventTicket, SessionTicket
from families.dsar import (
    ANONYMIZED_EMAIL,
    REDACTED,
    scrub_family,
    scrub_family_audit_logs,
)
from families.models import Family
from families.retention import protected_by

USED_SINCE = "used_since_anonymisation"


def used_since(family) -> bool:
    """New people or activity on an already anonymised family: the data there
    now is not a leftover."""
    when = family.anonymized_at
    return (
        family.last_name != REDACTED
        or family.attendees.exclude(first_name=REDACTED).exists()
        or family.registrations.filter(submitted_at__gte=when).exists()
        or family.attendees.filter(checkin_records__check_in_time__gte=when).exists()
    )


def leftovers(family) -> list[str]:
    parents = family.parents.all()
    found = []
    if parents.exclude(
        Q(allergies__isnull=True) | Q(allergies=""),
        Q(notes__isnull=True) | Q(notes=""),
    ).exists():
        found.append("parent health notes")
    if parents.filter(anonymized_at__isnull=True).exists():
        found.append("parent not marked anonymised")
    if family.registrations.exclude(contact_email=ANONYMIZED_EMAIL).exists():
        found.append("registration contact address")
    if any(
        model.objects.filter(
            attendee__family=family, external_ticket_code__isnull=False
        ).exists()
        for model in (EventTicket, SessionTicket)
    ):
        found.append("external ticket code")
    if count := scrub_family_audit_logs(family, dry_run=True):
        found.append(f"{count} audit log rows")
    return found


class Command(BaseCommand):
    help = (
        "Scrub again the families anonymised by an earlier version that left "
        "personal data behind. Reports only, unless --apply is given."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--apply",
            action="store_true",
            help="Really scrub. Cannot be undone.",
        )

    def handle(self, *args, **options):
        apply = options["apply"]
        prefix = "" if apply else "[dry-run] "
        now = timezone.now()
        scrubbed, skipped = 0, Counter()

        family_ids = list(
            Family.objects.filter(anonymized_at__isnull=False)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        for family_id in family_ids:
            with transaction.atomic():
                family = (
                    Family.objects.select_for_update()
                    .filter(pk=family_id, anonymized_at__isnull=False)
                    .first()
                )
                if family is None:
                    continue
                found = leftovers(family)
                if not found:
                    continue
                reason = USED_SINCE if used_since(family) else None
                reason = reason or protected_by(family, now=now)
                if reason:
                    skipped[reason] += 1
                    self.stdout.write(f"{prefix}skip {family_id}: {reason}")
                    continue
                self.stdout.write(f"{prefix}scrub {family_id}: {', '.join(found)}")
                scrubbed += 1
                if apply:
                    # Keep the original date: that is when it was anonymised.
                    scrub_family(family, when=family.anonymized_at)
                    scrub_family_audit_logs(family)

        if apply:
            AuditLog.objects.create(
                user=None,
                action="anonymize_rescrub",
                entity_type="Family",
                entity_id="batch",
                details={"families_scrubbed": scrubbed, "skipped": dict(skipped)},
            )
        summary = ", ".join(f"{n} {reason}" for reason, n in sorted(skipped.items()))
        self.stdout.write(
            self.style.SUCCESS(
                f"{prefix}{scrubbed} families {'scrubbed' if apply else 'to scrub'}, "
                f"{sum(skipped.values())} skipped{f' ({summary})' if summary else ''}."
            )
        )
        if not apply:
            self.stdout.write("Nothing was changed. Run again with --apply to scrub.")
