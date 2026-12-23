import logging
from datetime import timedelta

from django.utils import timezone

from checkins.models import AuditLog

from notifications.providers import can_send_in_bulk

from .emails import send_cancellation_email, send_payment_reminder_email
from .models import (
    PAYMENT_REMINDER_HOURS,
    PAYMENT_REMINDER_MIN_HOURS,
    Registration,
    RegistrationIdempotencyKey,
)
from .services import (
    cancel_unpaid_registration,
    claim_payment_reminder,
    release_payment_reminder,
    release_promo_code_use,
)

logger = logging.getLogger(__name__)

# How long a RegistrationIdempotencyKey row is kept before the sweep below
# hard-deletes it. Deliberately much longer than STALE_RESERVATION_AGE
# (views.py, 60s — "has the owning request died") or RESEND_COOLDOWN
# (models.py-adjacent, 10min — "is a resend allowed yet"): this is a
# completely different question, "could a retry of the original POST still
# plausibly arrive". A guardian's tab, or a network-level retry sitting
# behind it, isn't realistically going to resend a week-old request, and
# every row this app cares about elsewhere on a similar timescale
# (REGISTRATION_TTL_HOURS, PAYMENT_TTL_DAYS in models.py) is already gone
# well before 7 days.
IDEMPOTENCY_KEY_TTL_DAYS = 7


def sweep_expired_registrations():
    """Hard-delete unverified registrations past their TTL.

    Only ever deletes rows this app created. Phase 1 always sets
    created_new_family=True (every submission materializes a brand-new
    family), so deleting the family cascades to its parents/children/
    tickets and to the Registration row itself. The False branch isn't
    reachable yet (nothing sets it), but is written defensively per the
    Track 1 plan: a future "attach to an existing matched family" flow must
    never have the sweep delete that pre-existing family — only the
    specific attendee/ticket rows this registration itself created.
    """
    from families.models import Attendee

    expired = Registration.objects.filter(
        status=Registration.Status.PENDING_VERIFICATION,
        expires_at__lt=timezone.now(),
    ).select_related("family")

    swept = 0
    for registration in expired:
        release_promo_code_use(registration)
        if registration.created_new_family:
            registration.family.delete()
        else:
            # Attendees this registration created = everyone it issued a
            # ticket to, plus its stored guardian-only adults, who hold no
            # ticket and would otherwise be found by neither query and left
            # behind in the pre-existing family. Collected before the
            # registration is deleted, which drops the M2M links with it.
            attendee_ids = (
                list(registration.event_tickets.values_list("attendee_id", flat=True))
                + list(
                    registration.session_tickets.values_list("attendee_id", flat=True)
                )
                + list(registration.guardian_only_parents.values_list("pk", flat=True))
            )
            Attendee.objects.filter(id__in=attendee_ids).delete()
            registration.delete()
        swept += 1

    if swept:
        logger.info(
            "Registration expiry sweep: hard-deleted %d unverified registration(s)",
            swept,
        )


def sweep_unpaid_registrations():
    """Cancel (never hard-delete) pending_payment registrations past their
    payment TTL.

    Unlike pending_verification (never-real, spam-shaped) rows, these already
    passed email verification and represent a real family relationship —
    destroying their child data because payment was late has no upside and a
    real downside. Cancelling is reversible: staff can see the cancelled
    registration, contact the family, and manually re-open it if needed.
    """
    expired_ids = list(
        Registration.objects.filter(
            status=Registration.Status.PENDING_PAYMENT,
            expires_at__lt=timezone.now(),
        ).values_list("pk", flat=True)
    )

    cancelled = 0
    for registration_id in expired_ids:
        try:
            registration = cancel_unpaid_registration(registration_id)
            if registration is None:
                continue
            AuditLog.objects.create(
                user=None,
                action="registration_cancelled",
                entity_type="Registration",
                entity_id=str(registration.id),
                details={
                    "reference_code": registration.reference_code,
                    "reason": "unpaid",
                },
            )
            cancelled += 1
            send_cancellation_email(registration, unpaid=True)
        except Exception:
            # One bad row must not keep the rest from being swept.
            logger.exception("Could not cancel unpaid registration %s", registration_id)

    if cancelled:
        logger.info(
            "Registration expiry sweep: cancelled %d unpaid pending_payment "
            "registration(s)",
            cancelled,
        )


def send_payment_reminders():
    """Reminds guardians who have not paid, once, before
    sweep_unpaid_registrations cancels. A reminder that could not be sent is
    tried again on the next run, until too little time is left."""
    now = timezone.now()
    due_ids = list(
        Registration.objects.filter(
            status=Registration.Status.PENDING_PAYMENT,
            payment_reminder_sent_at__isnull=True,
            expires_at__gte=now + timedelta(hours=PAYMENT_REMINDER_MIN_HOURS),
            expires_at__lte=now + timedelta(hours=PAYMENT_REMINDER_HOURS),
        )
        .order_by("expires_at")
        .values_list("pk", flat=True)
    )

    sent = 0
    for registration_id in due_ids:
        if not can_send_in_bulk():
            logger.warning("Payment reminders paused: email is off or near its budget")
            break
        try:
            registration = claim_payment_reminder(registration_id)
            if registration is None:
                continue
            delivered = False
            try:
                delivered = send_payment_reminder_email(registration)
            finally:
                if not delivered:
                    release_payment_reminder(registration)
            sent += delivered
        except Exception:
            logger.exception("Could not remind registration %s", registration_id)

    if sent:
        logger.info("Sent %d payment reminder(s)", sent)


def sweep_idempotency_keys():
    """Hard-delete RegistrationIdempotencyKey rows older than
    IDEMPOTENCY_KEY_TTL_DAYS.

    Added 2026-09-24 (P3, gate review) alongside the reclaim logic in
    views.py::_reserve_idempotency_key — that handles a reservation whose
    owning request died within seconds; this handles the row existing at
    all once it's simply too old to matter. These rows exist purely to make
    a retried submit POST safe to replay (see RegistrationIdempotencyKey's
    docstring in models.py); once a retry of the original request is no
    longer plausible, the row has no purpose left.

    Includes orphaned rows (``registration`` already NULL) on purpose —
    that FK is SET_NULL rather than CASCADE specifically so a row can
    outlive the Registration it cached a response for (see the field's own
    comment), and an orphaned row is exactly as done being useful as one
    still pointing at a live Registration once it's past the TTL. No
    separate query needed: the filter is on ``created_at`` alone, which
    every row has regardless of whether ``registration`` is still set.
    """
    cutoff = timezone.now() - timedelta(days=IDEMPOTENCY_KEY_TTL_DAYS)
    deleted, _unused = RegistrationIdempotencyKey.objects.filter(
        created_at__lt=cutoff
    ).delete()
    if deleted:
        logger.info(
            "Registration expiry sweep: hard-deleted %d stale idempotency key row(s)",
            deleted,
        )


def run_registration_sweeps():
    """Combined entry point for the scheduled job — runs all three sweep
    passes: unverified-registration hard-delete, unpaid-registration
    cancel, and stale-idempotency-key hard-delete; then the unpaid reminders."""
    sweep_expired_registrations()
    sweep_unpaid_registrations()
    sweep_idempotency_keys()
    send_payment_reminders()
