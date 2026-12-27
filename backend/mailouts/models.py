import uuid

from django.db import models
from django.utils.translation import gettext_lazy as _


class SavedFilter(models.Model):
    """A named filter on one event's people. Holds the rule, never the people:
    ``criteria`` is field and choices, checked against audience.FIELDS every
    time it is used."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="saved_filters",
        verbose_name=_("Event"),
    )
    name = models.CharField(max_length=100, verbose_name=_("Name"))
    criteria = models.JSONField(default=dict, blank=True, verbose_name=_("Filter"))
    created_by = models.ForeignKey(
        "accounts.AdminUser",
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
        verbose_name=_("Created By"),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created At"))

    class Meta:
        verbose_name = _("Saved filter")
        verbose_name_plural = _("Saved filters")
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=["event", "name"], name="unique_filter_name_per_event"
            )
        ]

    def __str__(self) -> str:
        return self.name


class Mailout(models.Model):
    """One text sent once to the people a filter matched when it was sent.

    Its kind decides who it can reach: event information only that event's
    people, and an invitation only those who agreed to get them. Neither reaches
    anyone who has unsubscribed (OptOut).
    """

    class Kind(models.TextChoices):
        INFORMATION = "information", _("Event information")
        INVITATION = "invitation", _("Invitation")

    class Status(models.TextChoices):
        DRAFT = "draft", _("Draft")
        SENDING = "sending", _("Sending")
        SENT = "sent", _("Sent")
        STOPPED = "stopped", _("Stopped")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.CASCADE,
        related_name="mailouts",
        verbose_name=_("Event"),
    )
    kind = models.CharField(
        max_length=20,
        choices=Kind.choices,
        default=Kind.INFORMATION,
        verbose_name=_("Kind"),
    )
    # Not used by an invitation.
    criteria = models.JSONField(default=dict, blank=True, verbose_name=_("Filter"))
    subject = models.CharField(max_length=200, blank=True, verbose_name=_("Subject"))
    body = models.TextField(max_length=20000, blank=True, verbose_name=_("Text"))
    # Of the fill-ins and the footer: the one staff used while writing.
    language = models.CharField(max_length=2, default="sv", editable=False)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        verbose_name=_("Status"),
    )
    created_by = models.ForeignKey(
        "accounts.AdminUser",
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
        verbose_name=_("Created By"),
    )
    created_at = models.DateTimeField(auto_now_add=True, verbose_name=_("Created At"))
    sent_by = models.ForeignKey(
        "accounts.AdminUser",
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
        verbose_name=_("Sent By"),
    )
    queued_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("Sending Started At")
    )
    finished_at = models.DateTimeField(
        null=True, blank=True, verbose_name=_("Finished At")
    )
    # Why it stands still while it is being sent: a code from bulk.py, or
    # sending.RETRYING. Empty when it does not.
    held_by = models.CharField(max_length=20, blank=True, editable=False)

    class Meta:
        verbose_name = _("Mailout")
        verbose_name_plural = _("Mailouts")
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status"])]

    def __str__(self) -> str:
        return self.subject or str(self.id)


class MailoutRecipient(models.Model):
    """Who a mailout went to, and how it went.

    Personal data: deleted with the family, redacted by scrub_family and
    included in the family's data export (families/dsar.py).
    """

    class Status(models.TextChoices):
        PENDING = "pending", _("Waiting")
        SENDING = "sending", _("Sending")
        SENT = "sent", _("Sent")
        CAPTURED = "captured", _("Captured, not sent")
        FAILED = "failed", _("Failed")
        NO_ADDRESS = "no_address", _("No address")
        OPTED_OUT = "opted_out", _("Has said no to mailouts")

    class Reason(models.TextChoices):
        REFUSED = "refused", _("The mail server refused it")
        UNKNOWN = "unknown", _("The connection broke, so it may have arrived")
        EXPIRED = "expired", _("It could not be sent in time")
        STOPPED = "stopped", _("The mailout was stopped")
        BOUNCED = "bounced", _("It bounced, so the address may be wrong")

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    mailout = models.ForeignKey(
        Mailout, on_delete=models.CASCADE, related_name="recipients"
    )
    # None for an invitation: it goes to a consent, which has no family. Those
    # rows are cleared by invitations.py instead.
    family = models.ForeignKey(
        "families.Family",
        on_delete=models.CASCADE,
        null=True,
        related_name="mailout_recipients",
    )
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    reason = models.CharField(max_length=20, choices=Reason.choices, blank=True)
    complained = models.BooleanField(default=False)
    attempted_at = models.DateTimeField(null=True, blank=True)
    # Set when the server asked to have this address tried again later.
    retry_at = models.DateTimeField(null=True, blank=True)
    tries = models.PositiveSmallIntegerField(default=0)

    class Meta:
        verbose_name = _("Mailout recipient")
        verbose_name_plural = _("Mailout recipients")
        ordering = ["name"]
        indexes = [models.Index(fields=["mailout", "status"])]

    def __str__(self) -> str:
        return self.name


class OptOut(models.Model):
    """An address that wants no more mailouts, from any event. Mail about its
    own registration still goes out. See optout.py for why it is a hash."""

    address_hash = models.CharField(max_length=43, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self) -> str:
        return self.address_hash


class InvitationConsent(models.Model):
    """A yes to invitations, with what was asked and when. See invitations.py.

    Kept apart from the family and the registration, which are anonymised.
    """

    class Source(models.TextChoices):
        REGISTRATION = "registration", _("Registration for an event")
        WEBSITE = "website", _("Sign-up page on the website")

    address_hash = models.CharField(max_length=43, unique=True, editable=False)
    source = models.CharField(
        max_length=20,
        choices=Source.choices,
        default=Source.REGISTRATION,
        verbose_name=_("How they agreed"),
    )
    email = models.EmailField(verbose_name=_("Email"))
    name = models.CharField(max_length=255, blank=True, verbose_name=_("Name"))
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.SET_NULL,
        null=True,
        related_name="+",
        verbose_name=_("Event"),
    )
    event_name = models.CharField(
        max_length=255, blank=True, verbose_name=_("Agreed at")
    )
    wording = models.TextField(verbose_name=_("What they agreed to"))
    consented_at = models.DateTimeField(verbose_name=_("Agreed on"))
    confirmed_at = models.DateTimeField(verbose_name=_("Address confirmed on"))

    class Meta:
        verbose_name = _("Consent to invitations")
        verbose_name_plural = _("Consents to invitations")
        ordering = ["-consented_at"]

    def __str__(self) -> str:
        return self.email
