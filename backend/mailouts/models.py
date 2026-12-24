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

    Event information only: it always belongs to an event and can only reach
    that event's people, except those who have unsubscribed (OptOut).
    """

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
    family = models.ForeignKey(
        "families.Family", on_delete=models.CASCADE, related_name="mailout_recipients"
    )
    name = models.CharField(max_length=255)
    email = models.EmailField(blank=True)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.PENDING
    )
    reason = models.CharField(max_length=20, choices=Reason.choices, blank=True)
    attempted_at = models.DateTimeField(null=True, blank=True)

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
