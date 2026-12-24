import uuid

from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class _AttendeeSubclassAccessor:
    """Non-data descriptor giving Family.parents / Family.children as a QuerySet.

    If a Prefetch with `to_attr` has already populated the instance dict
    (e.g. Prefetch("attendees", queryset=Parent.objects.all(),
    to_attr="_prefetched_parents")), that list is returned wrapped in a thin proxy
    that also supports .first()/.exists(). Otherwise falls back to a live filtered
    QuerySet.

    The to_attr MUST be ``_prefetched_<name>``, never the bare ``parents`` /
    ``children``. Django decides whether a Prefetch has already been satisfied
    with ``hasattr(instance, to_attr)``; this descriptor makes that true for the
    bare name on every Family, so a ``to_attr="parents"`` Prefetch was silently
    skipped (found 2026-10-01: ``/api/families/`` ran 24 queries per family
    because the attendee, ticket and check-in prefetches never executed and every
    serializer fell back to live queries).
    """

    class _ListProxy:
        """Minimal QuerySet-like wrapper around a prefetched list."""

        def __init__(self, items):
            self._items = items

        def all(self):
            return self

        def exists(self):
            return bool(self._items)

        def first(self):
            return self._items[0] if self._items else None

        def filter(self, **kwargs):  # noqa: ARG002 — best-effort passthrough
            return self  # serializer only needs iteration; no complex filtering

        def __iter__(self):
            return iter(self._items)

        def __len__(self):
            return len(self._items)

        def __bool__(self):
            return bool(self._items)

    def __init__(self, subclass_name: str):
        self._subclass_name = subclass_name
        self._attr = ""

    def __set_name__(self, owner, name: str):
        self._attr = name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        # Populated by Prefetch(to_attr=...) — takes priority.
        cached = obj.__dict__.get(f"_prefetched_{self._attr}")
        if cached is not None:
            return self._ListProxy(cached)
        # Fall back to live queryset.
        import families.models as fm  # local to avoid module-level circular ref

        model = getattr(fm, self._subclass_name)
        return model.objects.filter(family=obj)


class Family(models.Model):
    parents = _AttendeeSubclassAccessor("Parent")
    children = _AttendeeSubclassAccessor("Child")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    last_name = models.CharField(
        max_length=255, verbose_name=_("Last Name"), blank=True, default=""
    )
    last_participation_date = models.DateTimeField(
        null=True, blank=True, verbose_name=_("Last Participation Date")
    )
    external_booking_id = models.CharField(
        max_length=255,
        null=True,
        blank=True,
        unique=True,
        verbose_name=_("External Booking ID"),
        help_text=_("Booking ID from the external registration system (e.g. '10869')."),
    )
    anonymized_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Anonymized At"),
        help_text=_(
            "Set when GDPR retention anonymization scrubbed this family's PII."
        ),
    )
    # Starts the retention clock of a family that never checks in. Families
    # older than the field carry the time of the migration that added it.
    created_at = models.DateTimeField(
        default=timezone.now, editable=False, verbose_name=_("Created At")
    )

    class Meta:
        db_table = "families"
        verbose_name = _("Family")
        verbose_name_plural = _("Families")
        ordering = ["last_name"]
        indexes = [
            models.Index(fields=["last_name"]),
        ]
        # The two GDPR duties need permissions of their own, because neither is
        # expressible with the four Django generates.
        #
        # ``export`` is a GET, so under model permissions it would be gated on
        # ``view_family`` — the same permission that opens the check-in screen's
        # family lookup. A DSAR export is not that: it is every parent's contact
        # details, every child's allergy and medical-note text, and the whole
        # audit trail, in one downloadable file. A volunteer working the door
        # needs the former and must not have the latter.
        #
        # ``erase`` is a POST, so it would be gated on ``add_family`` — a
        # permission that reads as harmless and in fact hard-deletes a family
        # and cascades to its children. Mapping an irreversible erasure onto
        # "can create" is the kind of mistake that is only wrong once.
        #
        # Names are plain English rather than gettext strings on purpose:
        # ``Permission.name`` is written to the database at migration time, so a
        # lazy string would freeze whichever language happened to be active
        # then. Django stores its own "Can add family" untranslated for the same
        # reason.
        permissions = [
            ("export_family_dsar", "Can export a family's data (GDPR access)"),
            ("erase_family_dsar", "Can erase a family's data (GDPR erasure)"),
        ]

    def __str__(self) -> str:
        if self.last_name:
            return self.last_name
        return (
            f"Family {self.id}"
            if not self.parents.exists()
            else f"{self.parents.first().name}'s family"
        )

    @property
    def display_name(self) -> str:
        """
        Returns a formatted display name for the family.

        Returns:
            str: "{last_name}" or a fallback based on family ID or parent name
        """
        if self.last_name:
            return self.last_name
        return (
            f"Family {self.id}"
            if not self.parents.exists()
            else f"{self.parents.first().name}'s family"
        )


class Attendee(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    first_name = models.CharField(max_length=255, verbose_name=_("First Name"))
    last_name = models.CharField(
        max_length=255, verbose_name=_("Last Name"), blank=True, default=""
    )
    last_participation_date = models.DateTimeField(
        null=True, blank=True, verbose_name=_("Last Participation Date")
    )
    anonymized_at = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name=_("Anonymized At"),
        help_text=_(
            "Set when GDPR retention anonymization scrubbed this attendee's PII."
        ),
    )
    family = models.ForeignKey(
        Family,
        related_name="attendees",
        on_delete=models.CASCADE,
        verbose_name=_("Family"),
    )

    class Meta:
        db_table = "attendees"
        verbose_name = _("Attendee")
        verbose_name_plural = _("Attendees")
        ordering = ["last_name", "first_name"]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @property
    def has_ticket(self) -> bool:
        """
        Check if the attendee has any type of ticket.

        Returns:
            bool: True if attendee has an event ticket or session ticket, False otherwise
        """
        return self.event_tickets.exists() or self.session_tickets.exists()

    def has_ticket_for(self, session) -> bool:
        """True if this attendee holds a ticket that covers ``session``: an
        EventTicket for the session's event, or a SessionTicket for that very
        session.

        The single helper the check-in gate asks (``checkins/eligibility.py``).
        ``has_ticket`` above is deliberately NOT event-scoped (any ticket for
        any event counts) and stays as it is for display
        (``ParentSerializer.get_ticket_details``); using it to gate check-in
        let a ticket for last year's event open this year's door.

        Whether a ticket is *confirmed* (self-serve registrations) is a
        separate question answered by ``registration_checkin_gate_error``.
        """
        return (
            self.event_tickets.filter(event_id=session.event_id).exists()
            or self.session_tickets.filter(session_id=session.pk).exists()
        )

    def get_ticket_type(self) -> str:
        """
        Get the type of ticket the attendee has.

        Returns:
            str: 'event' if attendee has an event ticket,
                 'session' if attendee has session tickets (but no event ticket),
                 'none' if attendee has no tickets

        Note: Event tickets take precedence over session tickets as they provide
              broader access to all sessions within an event.
        """
        if self.event_tickets.exists():
            return "event"
        elif self.session_tickets.exists():
            return "session"
        else:
            return "none"

    def get_ticket_details(self) -> dict:
        """
        Get detailed information about the attendee's tickets.

        Returns:
            dict: A dictionary containing ticket information with the following structure:
                  - ticket_type: 'event', 'session', or 'none'
                  - event_tickets: List of event ticket details (if any)
                  - session_tickets: List of session ticket details (if any)

        Example:
            {
                'ticket_type': 'event',
                'event_tickets': [{'id': '...', 'event': 'Conference 2025', 'event_id': '...'}],
                'session_tickets': []
            }

        Note:
            This method uses prefetched data if available to avoid N+1 queries.
            Ensure event_tickets and session_tickets are prefetched with select_related
            for optimal performance.
        """
        ticket_type = self.get_ticket_type()

        event_tickets_data = []
        session_tickets_data = []

        for event_ticket in self.event_tickets.all():
            event_tickets_data.append(
                {
                    "id": str(event_ticket.id),
                    "event": str(event_ticket.event.id),
                    "event_name": event_ticket.event.name,
                }
            )

        for session_ticket in self.session_tickets.all():
            session_tickets_data.append(
                {
                    "id": str(session_ticket.id),
                    "session": str(session_ticket.session.id),
                    "session_name": session_ticket.session.name,
                }
            )

        return {
            "ticket_type": ticket_type,
            "event_tickets": event_tickets_data,
            "session_tickets": session_tickets_data,
        }


class Parent(Attendee):
    class HealthConsentStatus(models.TextChoices):
        NOT_APPLICABLE = "not_applicable", _("No health information indicated")
        GRANTED = "granted", _("Consented to recording details")
        DECLINED = "declined", _("Declined to have details recorded")
        WITHDRAWN = "withdrawn", _("Withdrew previously granted consent")
        NEEDS_RECONFIRMATION = (
            "needs_reconfirmation",
            _("Consent needs to be reconfirmed"),
        )

    phone = models.CharField(
        max_length=50, null=True, blank=True, verbose_name=_("Phone")
    )
    phone_locked = models.BooleanField(
        default=False,
        verbose_name=_("Phone Locked"),
        help_text=_("When checked, re-imports will not overwrite this phone number."),
    )
    email = models.EmailField(null=True, blank=True, verbose_name=_("Email"))
    email_locked = models.BooleanField(
        default=False,
        verbose_name=_("Email Locked"),
        help_text=_("When checked, re-imports will not overwrite this email address."),
    )
    relationship_type = models.CharField(
        max_length=64, verbose_name=_("Relationship Type")
    )
    allergies = models.TextField(null=True, blank=True, verbose_name=_("Allergies"))
    notes = models.TextField(null=True, blank=True, verbose_name=_("Notes"))
    health_consent_status = models.CharField(
        max_length=32,
        choices=HealthConsentStatus.choices,
        default=HealthConsentStatus.NOT_APPLICABLE,
        verbose_name=_("Health Data Consent Status"),
    )
    health_consent_by = models.ForeignKey(
        "self",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="adult_health_consents_attested",
        verbose_name=_("Health Consent Given By"),
        help_text=_(
            "Whoever attested to this consent decision — at initial "
            "registration, the registrant present filling in the form on "
            "behalf of the whole party (same attestor as a child's "
            "consent); may be this same parent when self-attesting."
        ),
    )
    health_consent_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("Health Consent Recorded At")
    )
    health_consent_notice_version = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        verbose_name=_("Health Consent Notice Version"),
    )

    class Meta:
        db_table = "parents"
        verbose_name = _("Parent")
        verbose_name_plural = _("Parents")
        ordering = ["last_name", "first_name"]

    @property
    def name(self) -> str:
        """Read-only shim for legacy code that accesses parent.name."""
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self) -> str:
        return f"{self.name} ({self.relationship_type})"

    def save(self, *args, **kwargs):
        """Same invariant as Child.save() — see there for the rationale.
        Kept as a near-duplicate rather than a shared mixin: this mirrors
        the roadmap's explicit "additive on Parent first, Attendee-level
        unification later" migration path (see
        docs/roadmap/event_registration_ux_case_catalog.md §10.1) rather
        than touching Child's already-shipped consent machinery.
        """
        has_text = bool(self.allergies or self.notes)
        live_statuses = (
            self.HealthConsentStatus.GRANTED,
            self.HealthConsentStatus.NEEDS_RECONFIRMATION,
        )
        if has_text and self.health_consent_status not in live_statuses:
            self.health_consent_status = self.HealthConsentStatus.NEEDS_RECONFIRMATION
            update_fields = kwargs.get("update_fields")
            if (
                update_fields is not None
                and "health_consent_status" not in update_fields
            ):
                kwargs["update_fields"] = [*update_fields, "health_consent_status"]
        super().save(*args, **kwargs)


class Child(Attendee):
    class HealthConsentStatus(models.TextChoices):
        NOT_APPLICABLE = "not_applicable", _("No health information indicated")
        GRANTED = "granted", _("Guardian consented to recording details")
        DECLINED = "declined", _("Guardian declined to have details recorded")
        WITHDRAWN = "withdrawn", _("Guardian withdrew previously granted consent")
        NEEDS_RECONFIRMATION = (
            "needs_reconfirmation",
            _("Consent needs to be reconfirmed"),
        )

    birthdate = models.DateField(null=True, blank=True, verbose_name=_("Birthdate"))
    allergies = models.TextField(null=True, blank=True, verbose_name=_("Allergies"))
    notes = models.TextField(null=True, blank=True, verbose_name=_("Notes"))
    health_consent_status = models.CharField(
        max_length=32,
        choices=HealthConsentStatus.choices,
        default=HealthConsentStatus.NOT_APPLICABLE,
        verbose_name=_("Health Data Consent Status"),
    )
    health_consent_by = models.ForeignKey(
        "Parent",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="health_consents_given",
        verbose_name=_("Health Consent Given By"),
    )
    health_consent_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("Health Consent Recorded At")
    )
    health_consent_notice_version = models.CharField(
        max_length=32,
        null=True,
        blank=True,
        verbose_name=_("Health Consent Notice Version"),
    )

    class Meta:
        db_table = "children"
        verbose_name = _("Child")
        verbose_name_plural = _("Children")
        ordering = ["last_name", "first_name"]

    def __str__(self) -> str:
        return f"{self.first_name} {self.last_name}"

    def save(self, *args, **kwargs):
        """
        Invariant: health text may only be present alongside an active
        consent decision (granted) or while quarantined pending one
        (needs_reconfirmation). Any other status — none, declined,
        withdrawn — must never carry text; catch violations from paths that
        bypass the consent-capture UI (bulk imports, seed scripts, direct
        ORM/admin edits) by quarantining instead of trusting the status
        that was set.
        """
        has_text = bool(self.allergies or self.notes)
        live_statuses = (
            self.HealthConsentStatus.GRANTED,
            self.HealthConsentStatus.NEEDS_RECONFIRMATION,
        )
        if has_text and self.health_consent_status not in live_statuses:
            self.health_consent_status = self.HealthConsentStatus.NEEDS_RECONFIRMATION
            update_fields = kwargs.get("update_fields")
            if (
                update_fields is not None
                and "health_consent_status" not in update_fields
            ):
                kwargs["update_fields"] = [*update_fields, "health_consent_status"]
        super().save(*args, **kwargs)
