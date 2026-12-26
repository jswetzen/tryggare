import ssl
import uuid
from email.utils import parseaddr

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.mail import get_connection
from django.core.validators import validate_email
from django.db import models, transaction
from django.utils.translation import gettext_lazy as _

from .secrets import seal, unseal
from .seeding import LETTERMINT_HOST

# Their terms forbid bulk mail, so the setting cannot switch it on by mistake.
BULK_FORBIDDEN_HOSTS = ("simply.com",)


def validate_sender(value: str) -> None:
    """An address, with or without a name: "Lägret <info@example.com>"."""
    validate_email(parseaddr(value)[1])


class MailProvider(models.Model):
    """A server mail goes through, set up in Django admin.

    At most one carries registration mail and at most one the mailouts; it may
    be the same one. The first is created from the environment (seeding.py).
    """

    class Kind(models.TextChoices):
        SMTP = "smtp", _("Mail server (SMTP)")
        LETTERMINT = "lettermint", "Lettermint"

    class Encryption(models.TextChoices):
        STARTTLS = "starttls", _("STARTTLS (usually port 587)")
        TLS = "tls", _("TLS from the start (usually port 465)")
        NONE = "none", _("None (usually port 25)")

    class PauseReason(models.TextChoices):
        BOUNCES = "bounces", _("Too many mails bounced")
        COMPLAINTS = "complaints", _("A recipient reported a mailout as spam")

    name = models.CharField(max_length=100, verbose_name=_("Name"))
    kind = models.CharField(
        max_length=20,
        choices=Kind.choices,
        default=Kind.SMTP,
        verbose_name=_("Provider type"),
    )
    sender = models.CharField(
        max_length=254,
        validators=[validate_sender],
        verbose_name=_("Sender"),
        help_text=_(
            "For example info@example.com. The provider must be allowed to send "
            "from that domain."
        ),
    )
    postal_address = models.TextField(
        blank=True,
        max_length=500,
        verbose_name=_("Organizer's name and postal address"),
        help_text=_(
            "Shown at the end of every mail. Needed for mailouts, and Lettermint "
            "requires it in all mail."
        ),
    )
    for_registrations = models.BooleanField(
        default=False,
        verbose_name=_("Use for registration mail"),
        help_text=_(
            "Confirmations, payment and consent. Replaces the provider used now."
        ),
    )
    for_mailouts = models.BooleanField(
        default=False,
        verbose_name=_("Use for mailouts"),
        help_text=_("Mail to many at an event. Replaces the provider used now."),
    )
    allows_bulk = models.BooleanField(
        default=False,
        verbose_name=_("Allows bulk mail"),
        help_text=_(
            "Mailouts are only sent while this is on. Read the provider's terms "
            "first. Lettermint allows it, Simply.com does not."
        ),
    )
    mailouts_paused = models.BooleanField(
        default=False,
        verbose_name=_("Mailouts are paused"),
        help_text=_(
            "Turned on automatically before bounces or spam complaints reach the "
            "provider's limits. Find out why before you turn it off."
        ),
    )
    pause_reason = models.CharField(
        max_length=20,
        choices=PauseReason.choices,
        blank=True,
        editable=False,
        verbose_name=_("Paused because"),
    )
    # Bounces and complaints before this have been dealt with.
    resumed_at = models.DateTimeField(null=True, blank=True, editable=False)
    host = models.CharField(max_length=255, blank=True, verbose_name=_("Server"))
    port = models.PositiveIntegerField(default=587, verbose_name=_("Port"))
    encryption = models.CharField(
        max_length=10,
        choices=Encryption.choices,
        default=Encryption.STARTTLS,
        verbose_name=_("Encryption"),
        help_text=_("Choose none only for a server on your own network."),
    )
    verify_certificate = models.BooleanField(
        default=True,
        verbose_name=_("Check the server's certificate"),
        help_text=_(
            "Turn off only for a server on your own network with a certificate "
            "you made yourself."
        ),
    )
    username = models.CharField(
        max_length=255,
        blank=True,
        verbose_name=_("Username"),
        help_text=_("Leave empty if the server needs no login."),
    )
    password_encrypted = models.BinaryField(null=True, blank=True, editable=False)
    bulk_route = models.CharField(
        max_length=100,
        default="broadcast",
        blank=True,
        verbose_name=_("Route for mailouts"),
        help_text=_("The route's short name in Lettermint."),
    )
    webhook_secret_encrypted = models.BinaryField(null=True, blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        verbose_name = _("Mail provider")
        verbose_name_plural = _("Mail providers")
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(
                fields=[field],
                condition=models.Q(**{field: True}),
                name=f"one_mail_provider_{field}",
            )
            for field in ("for_registrations", "for_mailouts")
        ]

    def __str__(self) -> str:
        return self.name

    def clean(self):
        super().clean()
        if self.kind == self.Kind.SMTP and not self.host:
            raise ValidationError({"host": _("Write the server's address.")})
        if self.allows_bulk and self.forbids_bulk:
            raise ValidationError(
                {"allows_bulk": _("This provider's terms forbid bulk mail.")}
            )

        if self.kind == self.Kind.LETTERMINT and not self.postal_address.strip():
            raise ValidationError(
                {"postal_address": _("Lettermint requires it in every mail.")}
            )

    def validate_constraints(self, exclude=None):
        """Not checked in forms: save() takes the purpose from the other one."""

    def save(self, *args, **kwargs):
        if self.kind == self.Kind.SMTP and not self.username:
            self.password_encrypted = None
        with transaction.atomic():
            others = MailProvider.objects.exclude(pk=self.pk)
            for field in ("for_registrations", "for_mailouts"):
                if getattr(self, field):
                    others.filter(**{field: True}).update(**{field: False})
            super().save(*args, **kwargs)

    @property
    def server(self) -> str:
        host = LETTERMINT_HOST if self.kind == self.Kind.LETTERMINT else self.host
        return host.strip().lower().rstrip(".")

    @property
    def forbids_bulk(self) -> bool:
        return any(
            self.server == name or self.server.endswith(f".{name}")
            for name in BULK_FORBIDDEN_HOSTS
        )

    def set_password(self, password: str) -> None:
        self.password_encrypted = seal(password)

    def set_webhook_secret(self, secret: str) -> None:
        self.webhook_secret_encrypted = seal(secret)

    def webhook_secret(self) -> str:
        return unseal(self.webhook_secret_encrypted)

    def connection(self):
        """Not opened yet. Raises SecretUnreadable."""
        lettermint = self.kind == self.Kind.LETTERMINT
        encryption = self.Encryption.STARTTLS if lettermint else self.encryption
        connection = get_connection(
            host=self.server,
            port=587 if lettermint else self.port,
            username="lettermint" if lettermint else self.username,
            password=unseal(self.password_encrypted),
            use_tls=encryption == self.Encryption.STARTTLS,
            use_ssl=encryption == self.Encryption.TLS,
            timeout=settings.EMAIL_TIMEOUT,
        )
        if not (lettermint or self.verify_certificate):
            context = ssl.create_default_context()
            context.check_hostname = False
            context.verify_mode = ssl.CERT_NONE
            connection.ssl_context = context
        return connection


class MailTestMode(models.Model):
    """One row for the whole installation. See testmode.py."""

    enabled = models.BooleanField(
        default=False,
        verbose_name=_("Test mode is on"),
        help_text=_(
            "Only the addresses below get mail. All other mail is captured: you "
            "can read it under Captured emails for a week, but it is never sent, "
            "not even when you turn test mode off."
        ),
    )
    addresses = models.TextField(
        blank=True,
        verbose_name=_("Addresses that get real mail"),
        help_text=_("One per line. If it is empty, nobody gets mail."),
    )
    updated_at = models.DateTimeField(auto_now=True, verbose_name=_("Updated at"))

    class Meta:
        verbose_name = _("Test mode")
        verbose_name_plural = _("Test mode")

    def __str__(self) -> str:
        return str(_("On") if self.enabled else _("Off"))

    def listed(self) -> list[str]:
        return [a.strip().lower() for a in self.addresses.splitlines() if a.strip()]

    def clean(self):
        super().clean()
        for address in self.listed():
            try:
                validate_email(address)
            except ValidationError as exc:
                raise ValidationError(
                    {
                        "addresses": _("%(address)s is not an email address.")
                        % {"address": address}
                    }
                ) from exc

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)


class CapturedMail(models.Model):
    """A mail that test mode kept from being sent."""

    to = models.CharField(max_length=254, verbose_name=_("To"))
    subject = models.CharField(max_length=500, verbose_name=_("Subject"))
    body = models.TextField(verbose_name=_("Text"))
    mailout = models.BooleanField(default=False, verbose_name=_("From a mailout"))
    captured_at = models.DateTimeField(
        auto_now_add=True, db_index=True, verbose_name=_("Captured on")
    )

    class Meta:
        verbose_name = _("Captured email")
        verbose_name_plural = _("Captured emails")
        ordering = ["-captured_at"]

    def __str__(self) -> str:
        return self.subject


class EmailSendLog(models.Model):
    """One row per mail handed to a mail server.

    Exists solely to let the send limits count sends in a trailing window:
    providers.py for registration mail, bulk.py for mailouts, each its own.
    """

    class Channel(models.TextChoices):
        REGISTRATION = "registration"
        MAILOUT = "mailout"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sent_at = models.DateTimeField(auto_now_add=True)
    channel = models.CharField(
        max_length=20, choices=Channel.choices, default=Channel.REGISTRATION
    )

    class Meta:
        indexes = [models.Index(fields=["channel", "sent_at"])]
