"""Plain-ORM payment-state logic (matches families/services.py's convention:
no DRF coupling — callers own validation, error handling, and audit logging).
"""

from dataclasses import dataclass, replace
from datetime import timedelta
from decimal import Decimal
from enum import Enum
from typing import Literal

from django.core.exceptions import ObjectDoesNotExist
from django.db import transaction
from django.db.models import Count, F, Q
from django.db.models.functions import Greatest
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from events.models import EventTicket, PromoCode, SessionTicket, TicketType

from .emails import send_confirmation_email, send_payment_instructions_email
from .models import (
    PAYMENT_REMINDER_HOURS,
    PAYMENT_REMINDER_MIN_HOURS,
    ZERO,
    Payment,
    PaymentEvent,
    Registration,
    default_payment_expires_at,
)


class InvalidPaymentTransition(Exception):
    """Raised when a payment/registration state-changing function is asked to
    act on a Payment/Registration that isn't in the right state for it.
    Callers (the admin actions) catch this per-row rather than letting one
    bad row abort a bulk action."""


# ---------------------------------------------------------------------------
# Ticket-type capacity (registration dev-cycle round 4, increment 2; race/
# deadlock fix and the sold-count query shared out to admin + the wizard in
# the gate-review revision, both 2026-09-25).
#
# Shared by registrations/views.py (guest self-serve submission — the one
# path that actually enforces capacity), events/admin.py (EventTicket/
# SessionTicket add-form's passive over-capacity warning — advisory only,
# see reserve_ticket_type_capacity's own docstring for why the guest path
# is different), and this module's own ticket-type-change wizard
# (TicketTypeChangePlan.capacity_warning below). One "what counts as sold"
# rule read from three call sites, not three copies that could drift.
# ---------------------------------------------------------------------------


class TicketTypeSoldOut(Exception):
    """Raised by reserve_ticket_type_capacity when a registration's
    selections can't fit within a TicketType's capacity. Deliberately a
    plain exception, not DRF's ValidationError — this module stays
    framework-agnostic per its own module docstring above.
    registrations/views.py (the only caller that needs an HTTP-shaped
    error) translates this into its own
    ``{"ticket_type": [...], "code": "ticket_sold_out"}`` response."""

    def __init__(self, ticket_type):
        self.ticket_type = ticket_type
        super().__init__(f'"{ticket_type.name}" is sold out.')


def _not_cancelled_q() -> Q:
    """Every Registration status except CANCELLED — see
    ticket_type_sold_count's docstring for the full reasoning against
    tasks.py's sweeps. Split out because sold_counts_for_event needs the
    identical predicate applied twice (once per ticket kind); a second,
    independently-typed copy is exactly the kind of drift this module
    exists to prevent.

    A NULL ``registration`` (a staff-created or imported ticket — see
    EventTicket.registration's own help_text) always counts: it can never
    become CANCELLED by construction, so it represents a real, indefinite
    seat. That has to be spelled out as an explicit ``isnull`` branch
    rather than folded into a bare ``~Q(registration__status=CANCELLED)``
    — Django's NOT over a nullable LEFT OUTER JOIN evaluates to SQL NULL
    (neither true nor false) for a row whose join side is empty, which
    WHERE then drops, silently excluding exactly the staff-created rows
    this is supposed to count.
    """
    return Q(registration__isnull=True) | ~Q(
        registration__status=Registration.Status.CANCELLED
    )


def ticket_type_sold_count(ticket_type) -> int:
    """How many currently-consuming tickets exist against a single
    ``ticket_type``. "Consuming" means every Registration.Status *except*
    CANCELLED — picked to agree with what the sweeps in
    registrations/tasks.py already do to the statuses, not chosen fresh:

    * PENDING_VERIFICATION: Registration's own docstring says these rows
      are "materialized immediately" at submission, tickets included — so
      a not-yet-verified guardian is already holding a real seat, for up
      to REGISTRATION_TTL_HOURS. D2 (product decision, 2026-09-25,
      confirmed unchanged on review): an abandoned pending_verification
      row holds its seat for the full 48h TTL exactly like a real one —
      there is no way to tell them apart before the sweep runs, and
      guessing would mean either occasionally overselling a real
      guardian's seat to a phantom or occasionally bouncing a real
      guardian because of someone else's abandoned attempt.
      sweep_expired_registrations() then hard-deletes the row (cascading
      to its tickets) once that TTL passes, which is what actually frees
      the seat — there's no "expired but unswept" case to special-case
      here, since until the sweep runs the row is still real and still
      occupying the seat it always was.
    * PENDING_PAYMENT: same reasoning for the PAYMENT_TTL_DAYS window.
      sweep_unpaid_registrations() flips these to CANCELLED (never
      deletes) once expired, which this query already excludes — the seat
      frees itself the moment that sweep runs.
    * PENDING_REVIEW: a real registration sitting on a staff decision, not
      a self-expiring hold. It keeps its seat until a human cancels it.
    * CONFIRMED: obviously counts.
    * CANCELLED: never counts — every path that reaches this status (staff
      cancelling directly, or either sweep above) means exactly "this seat
      is free again".

    A session_bundle TicketType materializes one SessionTicket row *per
    covered session* for the same attendee (_materialize_ticket in
    views.py) — raw COUNT would charge one guardian's single seat once per
    session in the bundle. Capacity is a per-attendee concept (one
    guardian occupies one seat against the type, whatever it bundles), so
    this counts distinct attendees for that kind instead of raw rows.

    Single-type, single-query — right for the wizard's one-type
    capacity_warning and the admin add-form's one-type post-save warning.
    For a whole event's ticket types at once (the public listing
    endpoints), use sold_counts_for_event instead: one of these per ticket
    type rendered is exactly the N+1 that function exists to avoid (R3,
    gate review 2026-09-25).
    """
    not_cancelled = _not_cancelled_q()
    if ticket_type.kind == TicketType.Kind.SESSION_BUNDLE:
        return (
            SessionTicket.objects.filter(ticket_type=ticket_type)
            .filter(not_cancelled)
            .values("attendee_id")
            .distinct()
            .count()
        )
    return (
        EventTicket.objects.filter(ticket_type=ticket_type)
        .filter(not_cancelled)
        .count()
    )


def sold_counts_for_event(event) -> dict:
    """{ticket_type_id (str): sold_count} for every TicketType on `event`
    that has sold anything, in two queries total regardless of how many
    ticket types the event has (R3, gate review 2026-09-25) — the version
    this replaced called ticket_type_sold_count once per ticket type
    rendered by registration_event_info/validate_promo_code, an N+1 on the
    public, unauthenticated form-load endpoint. A type absent from the
    returned dict has sold 0 — callers read it with
    ``counts.get(str(ticket_type.id), 0)``.

    Two GROUP BY aggregates, not one: an 'event'-kind type's seats are
    EventTicket rows (one row = one seat, so a plain COUNT is right); a
    'session_bundle'-kind type's seats are attendees, and one attendee
    produces several SessionTicket rows (one per covered session) — see
    ticket_type_sold_count's own docstring for why that needs
    COUNT(DISTINCT attendee_id) instead. No TicketType is ever both kinds
    (TicketType.kind is one fixed choice), so the two dicts never collide
    on a key.
    """
    not_cancelled = _not_cancelled_q()
    counts: dict = {}
    event_rows = (
        EventTicket.objects.filter(event=event, ticket_type__isnull=False)
        .filter(not_cancelled)
        .values("ticket_type_id")
        .annotate(n=Count("id"))
    )
    for row in event_rows:
        counts[str(row["ticket_type_id"])] = row["n"]

    bundle_rows = (
        SessionTicket.objects.filter(session__event=event, ticket_type__isnull=False)
        .filter(not_cancelled)
        .values("ticket_type_id")
        .annotate(n=Count("attendee_id", distinct=True))
    )
    for row in bundle_rows:
        counts[str(row["ticket_type_id"])] = row["n"]

    return counts


def reserve_ticket_type_capacity(needed_by_ticket_type: dict) -> None:
    """Race-safe, deadlock-safe capacity gate for a whole registration at
    once. ``needed_by_ticket_type`` is ``{TicketType instance: distinct
    attendee count in this registration selecting it}``. Raises
    TicketTypeSoldOut naming the first (in pk order) type that can't fit.

    Must be called inside the caller's ``transaction.atomic()`` block —
    see registrations/views.py::_create_registration, itself inside
    _execute_submit_registration's atomic block.

    R1 (gate review 2026-09-25, BLOCKING — a live verifier reproduced this
    as a bare 500 in 5/6 opposite-order pairs): this replaced a version
    that called ``select_for_update()`` once per attendee, in whatever
    order the frontend's parents[]/children[] arrays happened to submit
    them. Two concurrent registrations each picking the same two
    capacity-limited types in *opposite* order would lock them in opposite
    order too — a textbook Postgres deadlock. Postgres can only deadlock
    between transactions racing to acquire the *same set* of row locks in
    *different* orders; one multi-row ``SELECT ... FOR UPDATE ... ORDER BY
    pk`` statement takes every lock this registration needs at once, in
    one deterministic order, so it can never be the losing half of that
    pattern no matter what order the attendees arrived in. See
    submit_registration's own deadlock/serialization-failure handling for
    the defence-in-depth backstop this doesn't make redundant — Postgres
    can still legitimately detect and abort a deadlock between this and
    some *other* lock-ordering elsewhere in the same transaction, and that
    must surface as a clean 503, not a bare 500, regardless.

    ``capacity is None`` (TicketType.capacity's own help_text: "leave
    blank for no limit") skips the capacity comparison for that type — it
    is still included in the same locked SELECT (simplest to just lock
    everything the registration asked for in one statement), the lock
    just never fails anything.
    """
    if not needed_by_ticket_type:
        return
    needed_by_pk = {
        ticket_type.pk: needed for ticket_type, needed in needed_by_ticket_type.items()
    }
    locked = (
        TicketType.objects.select_for_update()
        .filter(pk__in=needed_by_pk)
        .order_by("pk")
    )
    for ticket_type in locked:
        if ticket_type.capacity is None:
            continue
        needed = needed_by_pk[ticket_type.pk]
        sold = ticket_type_sold_count(ticket_type)
        if sold + needed > ticket_type.capacity:
            raise TicketTypeSoldOut(ticket_type)


def record_payment_event(
    payment: Payment,
    *,
    kind: str,
    amount: Decimal,
    note: str = "",
    created_by,
    require_pending_payment: bool = False,
) -> PaymentEvent:
    """The only path that creates a PaymentEvent — the append-only ledger
    Payment.status/balance are derived from. Atomically records the event,
    recomputes Payment.status, and — only if that recompute lands on PAID
    while the registration is still pending_payment — confirms the
    registration (mirrors the pre-ledger mark_payment_paid side effect
    exactly). Confirmation email is sent outside the transaction; the
    returned event's ``confirmation_email_sent`` says whether it left (None:
    this event confirmed nothing, so no mail was due).

    Lock order, here and everywhere both rows change: Registration, then
    Payment. It is what keeps a payment and the unpaid sweep from overwriting
    each other. ``require_pending_payment`` rejects the event, under that
    lock, if the registration has left pending_payment.

    C1: enforces two prefix invariants on the ledger before the new event is
    created, checked against cumulative totals *including* it:
    1. refunded can never exceed received — you can't refund money that was
       never received (this is what stopped a single oversized refund from
       jumping a partially_paid Payment straight to a pending-looking state
       while real money was still sitting un-returned).
    2. for a REFUNDED or ADJUSTMENT event specifically, received − refunded
       + adjusted − charged can't exceed amount. Deliberately *not* checked
       for a RECEIVED event — event_registration_ux_case_catalog.md §5.3
       makes overpayment (a negative balance, surfaced to staff as a
       "registrera återbetalning" action) an intentional, supported state,
       not a bug. Also not checked for CHARGED: a charge only ever *raises*
       what's owed (mirrors ADJUSTMENT's sign the other way), so it can
       never push this expression past ``amount`` — the same reasoning that
       exempts RECEIVED. Combined with invariant 1 (refunded events can
       only ever shrink this expression), the only event kinds invariant 2
       can actually reject are an oversized REFUNDED or an oversized
       ADJUSTMENT — either one writing off/refunding more than is
       currently owed.
    """
    if amount <= Decimal("0"):
        raise ValueError("PaymentEvent amount must be positive")
    if kind == PaymentEvent.Kind.CHARGED and not note.strip():
        # Mirrors PaymentEvent.clean()/the CheckConstraint — checked here
        # too so the caller gets ValueError before the transaction even
        # opens, rather than discovering it via a ValidationError raised
        # from inside PaymentEvent.save().
        raise ValueError("A charge must include a reason")

    should_send_confirmation = False
    with transaction.atomic():
        registration = Registration.objects.select_for_update().get(
            pk=payment.registration_id
        )
        # Locks the row and refreshes onto the *same* object the caller
        # passed in (rather than rebinding to a freshly fetched one) — some
        # callers (mark_payment_paid's own "already paid" guard) read
        # payment.status again afterwards and need to see this call's
        # effect, not a stale in-memory copy.
        payment.refresh_from_db(from_queryset=Payment.objects.select_for_update())
        if payment.status == Payment.Status.CANCELLED:
            raise InvalidPaymentTransition("Payment is cancelled")
        if (
            require_pending_payment
            and registration.status != Registration.Status.PENDING_PAYMENT
        ):
            raise InvalidPaymentTransition(
                f"Registration is {registration.status}, not pending_payment"
            )
        payment.registration = registration

        received, refunded, adjusted, charged = payment.ledger_totals()
        if kind == PaymentEvent.Kind.RECEIVED:
            received += amount
        elif kind == PaymentEvent.Kind.REFUNDED:
            refunded += amount
        elif kind == PaymentEvent.Kind.ADJUSTMENT:
            adjusted += amount
        elif kind == PaymentEvent.Kind.CHARGED:
            charged += amount

        if refunded > received:
            raise InvalidPaymentTransition("Cannot refund more than has been received")
        if (
            kind in (PaymentEvent.Kind.REFUNDED, PaymentEvent.Kind.ADJUSTMENT)
            and received - refunded + adjusted - charged > payment.amount
        ):
            raise InvalidPaymentTransition(
                "This would write off more than is currently owed"
            )

        event = PaymentEvent.objects.create(
            payment=payment, kind=kind, amount=amount, note=note, created_by=created_by
        )
        payment.recompute_status()

        if (
            payment.status == Payment.Status.PAID
            and registration.status == Registration.Status.PENDING_PAYMENT
        ):
            registration.status = Registration.Status.CONFIRMED
            registration.save(update_fields=["status"])
            should_send_confirmation = True

    event.confirmation_email_sent = (
        send_confirmation_email(registration) if should_send_confirmation else None
    )
    return event


def mark_payment_paid(payment: Payment, *, method: str, marked_by) -> bool | None:
    """Fast path: record the full outstanding balance as received in one
    shot — the common case where a family pays everything at once. For
    partial payments, refunds, or goodwill adjustments, record a
    PaymentEvent directly instead (see PaymentEventAdmin).

    Returns whether the confirmation email was sent (None: none was due)."""
    if payment.status not in (Payment.Status.PENDING, Payment.Status.PARTIALLY_PAID):
        raise InvalidPaymentTransition(f"Payment is already {payment.status}")
    if payment.registration.status != Registration.Status.PENDING_PAYMENT:
        raise InvalidPaymentTransition(
            f"Registration is {payment.registration.status}, not pending_payment"
        )

    outstanding = payment.balance
    # method/marked_by are written only once record_payment_event has
    # actually committed the transition — it re-reads the row under
    # select_for_update and can reject it (e.g. the hourly sweep cancelled
    # this payment concurrently), and a rejected transition must not leave
    # method/marked_by set on a payment with no matching PaymentEvent.
    event = record_payment_event(
        payment,
        kind=PaymentEvent.Kind.RECEIVED,
        amount=outstanding,
        created_by=marked_by,
        require_pending_payment=True,
    )
    payment.method = method
    payment.marked_by = marked_by
    payment.save(update_fields=["method", "marked_by"])
    return event.confirmation_email_sent


def confirm_registration_despite_balance(
    registration: Registration, *, confirmed_by
) -> bool:
    """Explicit staff-judgment-call path (case catalog §5.3: "de betalar
    resten på lägret") — confirms a pending_payment registration regardless
    of its outstanding balance. Deliberately separate from the ledger-driven
    auto-confirm in record_payment_event() so it's independently auditable:
    this is a staff decision to let someone in without full payment, not a
    consequence of money actually arriving. Returns whether the confirmation
    email was sent."""
    with transaction.atomic():
        # Re-read under lock rather than trusting the caller's in-memory
        # instance (e.g. an admin bulk action's queryset row) — otherwise a
        # concurrent transition (the hourly sweep cancelling this
        # registration past its payment TTL) can go unnoticed and this call
        # resurrects an already-cancelled registration. Mirrors
        # record_payment_event's own select_for_update re-read.
        registration.refresh_from_db(
            from_queryset=Registration.objects.select_for_update()
        )
        if registration.status != Registration.Status.PENDING_PAYMENT:
            raise InvalidPaymentTransition(
                f"Registration is {registration.status}, not pending_payment"
            )

        registration.status = Registration.Status.CONFIRMED
        registration.save(update_fields=["status"])

    return send_confirmation_email(registration)


def release_promo_code_use(registration: Registration) -> None:
    """Gives back a PromoCode slot a registration consumed but never
    completed — identical semantics to TicketType.capacity's (unimplemented)
    release, per event_registration_ux_case_catalog.md §5.4. Called from
    the unverified sweep (tasks.py) and _cancel_locked — the ways a
    registration that used a code can end without confirming. An F()-based update so
    concurrent releases can't race each other; floored at 0 defensively
    (Greatest), though in practice each registration's promo use is only
    ever released once, since the call sites are mutually exclusive by
    status transition."""
    if registration.promo_code_id is None:
        return
    PromoCode.objects.filter(pk=registration.promo_code_id).update(
        uses_count=Greatest(F("uses_count") - 1, 0)
    )


def _cancel_locked(registration: Registration) -> None:
    """Cancels a registration the caller has locked and checked. The Payment
    follows only while untouched: one with money on it keeps its status."""
    registration.status = Registration.Status.CANCELLED
    registration.save(update_fields=["status"])
    payment = (
        Payment.objects.select_for_update().filter(registration=registration).first()
    )
    if payment is not None and payment.status == Payment.Status.PENDING:
        payment.status = Payment.Status.CANCELLED
        payment.save(update_fields=["status"])
    release_promo_code_use(registration)


def cancel_registration(registration: Registration) -> bool:
    """Staff cancellation. False if it was already cancelled."""
    with transaction.atomic():
        registration.refresh_from_db(
            from_queryset=Registration.objects.select_for_update()
        )
        if registration.status == Registration.Status.CANCELLED:
            return False
        _cancel_locked(registration)
    return True


def cancel_unpaid_registration(registration_id) -> Registration | None:
    """The unpaid sweep's cancellation of one registration. Everything the
    sweep's query saw is checked again under the lock: a payment may have
    confirmed the registration since. None if it no longer qualifies."""
    with transaction.atomic():
        registration = (
            Registration.objects.select_for_update().filter(pk=registration_id).first()
        )
        if (
            registration is None
            or registration.status != Registration.Status.PENDING_PAYMENT
            or not registration.is_expired
        ):
            return None
        payment = getattr(registration, "payment", None)
        if payment is not None and payment.balance <= ZERO:
            return None
        _cancel_locked(registration)
    return registration


def claim_payment_reminder(registration_id) -> Registration | None:
    """Marks one registration as reminded and returns it, or None if no
    reminder is due. The mark is committed before the mail is sent, so of
    several schedulers only one sends it; see release_payment_reminder."""
    now = timezone.now()
    with transaction.atomic():
        registration = (
            Registration.objects.select_for_update().filter(pk=registration_id).first()
        )
        if (
            registration is None
            or registration.status != Registration.Status.PENDING_PAYMENT
            or registration.payment_reminder_sent_at is not None
            or not payment_reminder_window(now, registration.expires_at)
            or registration.event.end_date < timezone.localdate()
        ):
            return None
        payment = getattr(registration, "payment", None)
        if payment is None or payment.balance <= ZERO:
            return None
        registration.payment_reminder_sent_at = now
        registration.save(update_fields=["payment_reminder_sent_at"])
    return registration


def payment_reminder_window(now, expires_at) -> bool:
    left = expires_at - now
    return (
        timedelta(hours=PAYMENT_REMINDER_MIN_HOURS)
        <= left
        <= timedelta(hours=PAYMENT_REMINDER_HOURS)
    )


def release_payment_reminder(registration: Registration) -> None:
    """Undoes the claim after a failed send, so the next run tries again."""
    Registration.objects.filter(
        pk=registration.pk,
        payment_reminder_sent_at=registration.payment_reminder_sent_at,
    ).update(payment_reminder_sent_at=None)


def resolve_pending_review(
    registration: Registration,
    *,
    action: Literal["confirm", "reject"],
    resolved_by,
) -> bool | None:
    """Gives pending_review (verify_registration's anti-spoofing dedup gate —
    a verified email matched an existing Parent on a *different* family) a
    real resolution path. Mirrors confirm_registration_despite_balance's
    pattern: a dedicated service function so every transition out of
    pending_review gets the same Payment handling, email, and (via the
    caller's admin action) audit log that every other transition gets —
    unlike the raw Django-admin field edit this replaces, which skipped all
    three.

    ``action="confirm"``: routes exactly like a from-scratch
    verify_registration call would have if the email hadn't matched another
    family — pending_payment (with the payment-instructions email) if this
    registration's Payment (already created at verify time whenever its
    total is nonzero) is outstanding, confirmed (with the confirmation
    email) otherwise.

    ``action="reject"``: cancels the registration, cancels its Payment if
    one exists and is still untouched, and releases any promo-code use.

    Returns whether the email was sent (None: a rejection sends none).
    """
    if action not in ("confirm", "reject"):
        raise ValueError(f"Unknown action: {action!r}")

    with transaction.atomic():
        registration.refresh_from_db(
            from_queryset=Registration.objects.select_for_update()
        )
        if registration.status != Registration.Status.PENDING_REVIEW:
            raise InvalidPaymentTransition(
                f"Registration is {registration.status}, not pending_review"
            )
        needs_payment = hasattr(registration, "payment")
        if action == "reject":
            _cancel_locked(registration)
        elif needs_payment:
            registration.status = Registration.Status.PENDING_PAYMENT
            registration.expires_at = default_payment_expires_at()
            registration.save(update_fields=["status", "expires_at"])
        else:
            registration.status = Registration.Status.CONFIRMED
            registration.save(update_fields=["status"])

    if action == "reject":
        return None
    if needs_payment:
        return send_payment_instructions_email(registration)
    return send_confirmation_email(registration)


# ---------------------------------------------------------------------------
# Ticket-type correction (case catalog §2.2 / §8.2)
# ---------------------------------------------------------------------------


class TicketTypeChangeRejected(Exception):
    """Raised when a ticket-type change must not happen at all — a type from
    another event, a retired type, or an unacknowledged age warning.

    Deliberately separate from InvalidPaymentTransition: that one means "the
    money is not in a state for this", this one means "this is not a legal
    re-tiering". Callers (the admin action) catch it per-row so one bad
    selection doesn't abort a bulk correction.
    """


class PriceEffect(str, Enum):
    """What ``change_attendee_ticket_type`` will do to the family's balance.

    Computed *before* the write so the admin's confirmation page can tell
    the operator which of these is about to happen — the whole point of the
    intermediate page is that nobody discovers the financial consequence
    afterwards.

    NONE
        No Payment to move (staff-created/imported ticket with no
        Registration, a free registration, a cancelled Payment), the price
        is unchanged, or the ticket carries no price snapshot to compare
        against.
    LEDGER_ADJUSTMENT
        The family owes *less* and the reduction fits inside what is still
        outstanding, so it is recorded as a PaymentEvent ADJUSTMENT — a
        write-off of part of a debt that still stands. ``Payment.amount``
        and ``price_at_registration`` are both left alone.
    LEDGER_CHARGE
        The family owes *more*, so it is recorded as a PaymentEvent
        CHARGED — the raise-what's-owed mirror of ADJUSTMENT. Unlike
        ADJUSTMENT, a charge is never rejected for size (there is no ceiling
        on what a family can be asked to pay), so this is the only outcome
        for delta > 0. ``Payment.amount`` and ``price_at_registration`` are
        both left alone.
    AMOUNT_REDUCED
        The reduction does *not* fit inside what is still outstanding (an
        ADJUSTMENT that size would be rejected by C1 invariant 2), so the
        ledger cannot express the change and the owed side — the Payment's
        own amount — moves instead.
    """

    NONE = "none"
    LEDGER_ADJUSTMENT = "ledger_adjustment"
    LEDGER_CHARGE = "ledger_charge"
    AMOUNT_REDUCED = "amount_reduced"


EFFECT_LABELS = {
    PriceEffect.NONE: _("No change to what the family owes."),
    PriceEffect.LEDGER_ADJUSTMENT: _(
        "Recorded as an adjustment on the payment ledger: the outstanding "
        "balance goes down by the difference."
    ),
    PriceEffect.LEDGER_CHARGE: _(
        "The amount owed goes up by the difference. The family has more to "
        "pay after this change."
    ),
    PriceEffect.AMOUNT_REDUCED: _(
        "The amount owed goes down by the difference. The family has "
        "already paid more than the new price, so the balance turns "
        "negative — repay the difference and record it as a refund."
    ),
}


@dataclass(frozen=True)
class TicketTypeChangePlan:
    """Everything the operator must be shown before the change is committed,
    and everything ``change_attendee_ticket_type`` needs to commit it.

    ``capacity_warning`` (D1/R4, product decision + gate review
    2026-09-25): staff may exceed a TicketType's capacity from this wizard,
    same stance as ``age_warning`` below — a warning to acknowledge, never
    a rejection. See ``_capacity_warning_for``.
    """

    ticket: EventTicket
    old_ticket_type: TicketType | None
    new_ticket_type: TicketType
    old_price: Decimal | None
    new_price: Decimal
    delta: Decimal
    payment: Payment | None
    effect: PriceEffect
    age_warning: str | None
    capacity_warning: str | None
    age_at_event: int | None
    # Set on the executed plan only: whether the confirmation email left, or
    # None when the change confirmed nothing.
    confirmation_email_sent: bool | None = None

    @property
    def effect_label(self) -> str:
        return EFFECT_LABELS[self.effect]

    @property
    def warnings(self) -> list[str]:
        """Every active warning on this plan, age first then capacity — a
        fixed order so the confirmation template and the group-
        acknowledgement banner always list them the same way. Both are
        acknowledged by the same single checkbox (R4: "one tick covers
        both" — batch semantics for per-warning acknowledgement are out of
        scope for this screen, same as TicketTriageMixin's existing
        one-tick-per-batch stance)."""
        return [w for w in (self.age_warning, self.capacity_warning) if w is not None]

    @property
    def requires_acknowledgement(self) -> bool:
        return bool(self.warnings)


# Revision round 1 (R2): a coordinator persona test had to eye-scan 212
# tickets to answer "is this child on the right tier?" by hand, because
# nothing on the changelist was filterable on that question. The predicate
# below is that filter's DB half; ``_age_window_mismatch`` just under it is
# the same rule stated for one ticket already loaded into Python, and
# ``_age_warning_for`` calls into it rather than repeating the comparison
# itself. Keeping both halves next to each other, deliberately not letting
# either drift into its own copy of "< min_birthdate or > max_birthdate", is
# the point: a filter that disagrees with the guarded wizard about who is
# mis-tiered is a worse failure than the scan it replaces.
#
# min_birthdate/max_birthdate are ordinary date columns on TicketType, so
# this is a plain field-to-field comparison — no annotate(), no date
# arithmetic, no migration. The rule those columns encode is settled: age
# at the event's *start date*, evaluated once, never recomputed as the
# event runs — there is no "legitimate birthday-crossing placement", a
# ticket either fits that one rule or it doesn't. TicketType.clean()
# (events/models.py) enforces that a saved bound actually states that rule
# — an anniversary of event.start_date — rather than some other date that
# would make this comparison silently mean something else.
AGE_MISMATCH_Q = Q(attendee__child__birthdate__lt=F("ticket_type__min_birthdate")) | Q(
    attendee__child__birthdate__gt=F("ticket_type__max_birthdate")
)

# The other half of "Åldern passar biljettypen": the two cases where the fit
# can't be evaluated at all (no Child row behind the attendee, or a Child
# with no birthdate recorded) *and* the assigned type actually has a window
# to check against. Mirrors the two early-return branches in
# ``_age_warning_for`` below.
UNCHECKABLE_AGE_FIT_Q = (
    Q(ticket_type__min_birthdate__isnull=False)
    | Q(ticket_type__max_birthdate__isnull=False)
) & (Q(attendee__child__isnull=True) | Q(attendee__child__birthdate__isnull=True))


def _age_window_mismatch(birthdate, ticket_type: TicketType) -> tuple[bool, bool]:
    """(too_old, too_young) for placing a child born on ``birthdate`` onto
    ``ticket_type``. The Python-side twin of ``AGE_MISMATCH_Q`` above — see
    its comment. ``_age_warning_for`` is the only caller; it exists as its
    own function so that comment has one predicate to point at, not two."""
    too_old = (
        ticket_type.min_birthdate is not None and birthdate < ticket_type.min_birthdate
    )
    too_young = (
        ticket_type.max_birthdate is not None and birthdate > ticket_type.max_birthdate
    )
    return too_old, too_young


def _age_warning_for(ticket: EventTicket, ticket_type: TicketType):
    """(warning, age_at_event) for putting ``ticket``'s attendee on
    ``ticket_type``.

    A *warning*, never a rejection. There is no "legitimate reason" a ticket
    can sit outside its type's window any more — age at event start is the
    whole rule — but a mis-tiering, once found, is still fixed by "a
    staff-initiated ticket-type change through the edit flow, visible and
    audited", not by this function refusing to move the ticket. Blocking
    the move here would leave the operator with no way to do the one thing
    a mis-tiering calls for.

    The window is compared against the attendee's *birthdate*, not a derived
    age, because that is how TicketType stores it (a cohort/årskurs window).
    ``age_at_event`` is returned alongside purely so the confirmation page
    can show the number a human actually reasons about, and uses the same
    ``reports.services.age_on`` the 0.2 changelist column uses — two age
    calculations in one codebase eventually disagree on a birthday boundary.
    """
    from reports.services import age_on

    has_window = (
        ticket_type.min_birthdate is not None or ticket_type.max_birthdate is not None
    )

    try:
        child = ticket.attendee.child
    except ObjectDoesNotExist:
        # A parent's ticket. No birthdate exists to check, and an adult
        # ticket type legitimately has no window either.
        if has_window:
            return (
                _(
                    "%(attendee)s is not registered as a child, so the age "
                    "range for %(ticket_type)s could not be checked."
                )
                % {
                    "attendee": str(ticket.attendee),
                    "ticket_type": ticket_type.name,
                },
                None,
            )
        return None, None

    age = age_on(child.birthdate, ticket.event.start_date)

    if not has_window:
        return None, age

    if child.birthdate is None:
        return (
            _(
                "No birthdate is recorded for %(attendee)s, so the age range "
                "for %(ticket_type)s could not be checked."
            )
            % {"attendee": str(ticket.attendee), "ticket_type": ticket_type.name},
            None,
        )

    too_old, too_young = _age_window_mismatch(child.birthdate, ticket_type)
    if not (too_old or too_young):
        return None, age

    return (
        _(
            "%(attendee)s was born %(birthdate)s and is %(age)s on the first "
            "day of the event, which falls outside the age range for "
            "%(ticket_type)s. Continue only if this is deliberate."
        )
        % {
            "attendee": str(ticket.attendee),
            "birthdate": child.birthdate.isoformat(),
            "age": age,
            "ticket_type": ticket_type.name,
        },
        age,
    )


def _capacity_warning_for(ticket_type: TicketType) -> str | None:
    """A warning (never a rejection — D1, product decision 2026-09-25:
    staff may exceed capacity from this wizard, the identical stance
    ``_age_warning_for`` above already takes on the age window) for moving
    one more ticket onto ``ticket_type``. None when the type has no
    configured capacity at all (TicketType.capacity's own help_text: blank
    means unlimited — guarded first, before touching the database) or the
    move still fits inside it.

    "+1", not a batch count: this wizard always moves exactly one
    EventTicket at a time (see plan_ticket_type_change's own docstring),
    so "sold count after this specific move" is simply
    ticket_type_sold_count(ticket_type) + 1 — unlike
    reserve_ticket_type_capacity, which totals several attendees at once
    for a brand-new registration.
    """
    if ticket_type.capacity is None:
        return None
    after = ticket_type_sold_count(ticket_type) + 1
    if after <= ticket_type.capacity:
        return None
    return str(
        _(
            "%(ticket_type)s would be over capacity (%(after)s/%(capacity)s) "
            "after this change. Continue only if this is deliberate."
        )
        % {
            "ticket_type": ticket_type.name,
            "after": after,
            "capacity": ticket_type.capacity,
        }
    )


def plan_ticket_type_change(
    ticket: EventTicket, new_ticket_type: TicketType
) -> TicketTypeChangePlan:
    """Validate a proposed re-tiering and work out what it would do, without
    writing anything. Raises TicketTypeChangeRejected for the three things
    that are never allowed; everything else — including an age mismatch — is
    reported back for the operator to decide on.
    """
    if new_ticket_type.event_id != ticket.event_id:
        raise TicketTypeChangeRejected(
            _("%(ticket_type)s belongs to a different event.")
            % {"ticket_type": str(new_ticket_type)}
        )
    if not new_ticket_type.is_active:
        raise TicketTypeChangeRejected(
            _("%(ticket_type)s has been retired and can no longer be assigned.")
            % {"ticket_type": new_ticket_type.name}
        )
    if ticket.ticket_type_id == new_ticket_type.id:
        raise TicketTypeChangeRejected(
            _("This ticket is already on %(ticket_type)s.")
            % {"ticket_type": new_ticket_type.name}
        )

    age_warning, age_at_event = _age_warning_for(ticket, new_ticket_type)
    capacity_warning = _capacity_warning_for(new_ticket_type)

    old_price = ticket.price_at_registration
    new_price = new_ticket_type.price
    payment = None
    if ticket.registration_id is not None:
        payment = getattr(ticket.registration, "payment", None)

    if old_price is None:
        # Nothing to compare against: this ticket was never priced into the
        # registration's total (staff-created, imported, or a flat-price
        # event). Inventing a charge from an absent snapshot would be a
        # guess, and price_at_registration is written once at submission and
        # never recomputed, so there is nothing to repair it from either.
        delta = ZERO
        effect = PriceEffect.NONE
    else:
        delta = new_price - old_price
        if payment is None or payment.status == Payment.Status.CANCELLED or delta == 0:
            effect = PriceEffect.NONE
        elif delta > 0:
            effect = PriceEffect.LEDGER_CHARGE
        elif payment.balance >= -delta:
            # The write-off fits inside what is still owed, which is exactly
            # what an ADJUSTMENT means.
            effect = PriceEffect.LEDGER_ADJUSTMENT
        else:
            effect = PriceEffect.AMOUNT_REDUCED

    return TicketTypeChangePlan(
        ticket=ticket,
        old_ticket_type=ticket.ticket_type,
        new_ticket_type=new_ticket_type,
        old_price=old_price,
        new_price=new_price,
        delta=delta,
        payment=payment,
        effect=effect,
        age_warning=age_warning,
        capacity_warning=capacity_warning,
        age_at_event=age_at_event,
    )


def change_attendee_ticket_type(
    ticket: EventTicket,
    *,
    new_ticket_type: TicketType,
    changed_by,
    acknowledge_warnings: bool = False,
) -> TicketTypeChangePlan:
    """Move one EventTicket onto another TicketType and carry the money with
    it. The safe version of the raw Django-admin field edit, which changed
    the type and left the family's balance describing the old one.

    Validates (hard failures, TicketTypeChangeRejected):
      * the new type belongs to the same Event as the ticket;
      * the new type is still ``is_active``;
      * it is not the type the ticket already has;
      * every warning on the plan (age, capacity — see
        TicketTypeChangePlan.warnings) has been acknowledged by the caller.
        ``acknowledge_warnings`` (renamed from ``acknowledge_age_warning``,
        R4/D1, gate review 2026-09-25) covers both with one flag — a
        capacity-over-limit move is exactly as staff-overridable as an
        age-window mismatch, so it shares the same single checkbox rather
        than adding a second one for a second warning.

    Warns (never blocks): the attendee's birthdate falling outside the new
    type's min/max window (``_age_warning_for``, case catalog §2.2), and
    the new type being at or over its configured capacity
    (``_capacity_warning_for``, D1).

    Writes:
      * ``EventTicket.ticket_type``;
      * and, depending on ``plan.effect``, a PaymentEvent ADJUSTMENT, a
        PaymentEvent CHARGED, or (only when a reduction doesn't fit inside
        what's outstanding) a new ``Payment.amount``.

    ``price_at_registration`` is never touched. It is the snapshot written
    once at submission that makes mid-sale price edits safe by construction
    (case catalog §9.4), and the operator-facing help text on that field
    promises exactly that. The correction therefore lands on the *owed*
    side, per case catalog §8.2 ("status and balance are orthogonal;
    edits update the owed side and the derived balance").

    The headline case — a 13-year-old sitting on the 0-12 ticket — makes the
    family owe *more*. That is a PaymentEvent CHARGED: the raise-what's-owed
    mirror of ADJUSTMENT, carrying its own mandatory reason (the tier-change
    note below), so the ledger says *why* the number moved instead of the
    old behaviour of silently rewriting ``Payment.amount``. A reduction is a
    PaymentEvent ADJUSTMENT when it fits inside what's still outstanding;
    when it doesn't (rejected outright by ``record_payment_event``'s C1
    invariant 2), ``Payment.amount`` moves instead, since the ledger cannot
    express a write-off larger than the debt it would erase. See
    ``PriceEffect``.

    Returns the executed plan, so the caller can audit-log and report exactly
    what happened.
    """
    plan = plan_ticket_type_change(ticket, new_ticket_type)
    if plan.requires_acknowledgement and not acknowledge_warnings:
        # Never None: requires_acknowledgement means plan.warnings is
        # non-empty (see its own property), so joining it always yields a
        # real message naming what needs acknowledging — age, capacity, or
        # both.
        raise TicketTypeChangeRejected(" ".join(plan.warnings))

    note = str(
        _("Ticket type changed from %(old)s to %(new)s")
        % {
            "old": plan.old_ticket_type.name if plan.old_ticket_type else _("none"),
            "new": plan.new_ticket_type.name,
        }
    )[:255]

    registration_to_confirm = None
    email_sent = None
    with transaction.atomic():
        # Re-read under lock rather than trusting the admin queryset's
        # snapshot, mirroring record_payment_event: another operator may have
        # re-tiered this same ticket between the confirmation page rendering
        # and this submit, and the delta shown was computed against the old
        # row.
        ticket.refresh_from_db(from_queryset=EventTicket.objects.select_for_update())
        if ticket.ticket_type_id != (
            plan.old_ticket_type.id if plan.old_ticket_type else None
        ):
            raise TicketTypeChangeRejected(
                _("This ticket was changed by someone else — review it again.")
            )

        ticket.ticket_type = new_ticket_type
        ticket.save(update_fields=["ticket_type"])

        if plan.effect == PriceEffect.LEDGER_ADJUSTMENT:
            email_sent = record_payment_event(
                plan.payment,
                kind=PaymentEvent.Kind.ADJUSTMENT,
                amount=-plan.delta,
                note=note,
                created_by=changed_by,
            ).confirmation_email_sent
        elif plan.effect == PriceEffect.LEDGER_CHARGE:
            # A charge is never rejected for size (no ceiling on what a
            # family can owe), so this is the whole story for delta > 0 —
            # unlike LEDGER_ADJUSTMENT there is no companion "doesn't fit"
            # fallback onto Payment.amount below.
            record_payment_event(
                plan.payment,
                kind=PaymentEvent.Kind.CHARGED,
                amount=plan.delta,
                note=note,
                created_by=changed_by,
            )
        elif plan.effect == PriceEffect.AMOUNT_REDUCED:
            payment = plan.payment
            # Registration before Payment: see record_payment_event.
            registration = Registration.objects.select_for_update().get(
                pk=payment.registration_id
            )
            payment.refresh_from_db(from_queryset=Payment.objects.select_for_update())
            payment.amount = payment.amount + plan.delta
            payment.save(update_fields=["amount"])
            payment.recompute_status()
            if (
                payment.status == Payment.Status.PAID
                and registration.status == Registration.Status.PENDING_PAYMENT
            ):
                # Same side effect record_payment_event owns for the ledger
                # path: a payment that lands on PAID confirms a registration
                # still waiting on money. Repeated here rather than folded
                # into that function, which is deliberately the *ledger's*
                # entry point and is not modified by this change.
                registration.status = Registration.Status.CONFIRMED
                registration.save(update_fields=["status"])
                registration_to_confirm = registration

    if registration_to_confirm is not None:
        email_sent = send_confirmation_email(registration_to_confirm)

    return replace(plan, confirmation_email_sent=email_sent)
