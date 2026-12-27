import smtplib
import ssl

from django import forms
from django.conf import settings
from django.contrib import admin, messages
from django.utils import timezone
from django.utils.translation import gettext_lazy as _

from .models import MailProvider
from .providers import SmtpProvider
from .secrets import SecretUnreadable, unseal


def _secret_field(label):
    return forms.CharField(
        required=False,
        label=label,
        strip=True,
        widget=forms.PasswordInput(
            render_value=False, attrs={"autocomplete": "new-password"}
        ),
    )


def _secret_help(sealed):
    if not sealed:
        return _("Nothing is stored.")
    try:
        unseal(sealed)
    except SecretUnreadable:
        return _("What is stored can no longer be read. Type it in again.")
    return _("Stored, and never shown again. Leave empty to keep it.")


def _advice(exc, provider):
    """What to change after a failed test, where the error alone is obscure."""
    if isinstance(exc, ssl.SSLCertVerificationError):
        return _(
            "The server's certificate is not trusted. If the server is your own, "
            "you can turn off the certificate check."
        )
    if isinstance(exc, ssl.SSLError | smtplib.SMTPServerDisconnected):
        return _("Try another kind of encryption, or another port.")
    if isinstance(exc, smtplib.SMTPNotSupportedError) and "STARTTLS" in str(exc):
        return _("The server does not offer STARTTLS. Try another encryption.")
    if isinstance(exc, ConnectionRefusedError) and provider.server in (
        "localhost",
        "127.0.0.1",
        "::1",
    ):
        return _(
            "In a container, localhost is Tryggare itself. Write the machine's "
            "address on the network instead, for example 192.168.1.10."
        )
    if isinstance(exc, smtplib.SMTPRecipientsRefused | smtplib.SMTPSenderRefused):
        return _(
            "The server may need to be told to accept mail from Tryggare's address."
        )
    return ""


class MailProviderForm(forms.ModelForm):
    password = _secret_field(_("Password or API token"))
    webhook_secret = _secret_field(_("Webhook secret"))
    test_to = forms.EmailField(
        required=False,
        label=_("Send a test to"),
        help_text=_("Sent through this provider when you save."),
    )

    class Meta:
        model = MailProvider
        fields = [
            "name",
            "kind",
            "sender",
            "postal_address",
            "for_registrations",
            "for_mailouts",
            "allows_bulk",
            "mailouts_paused",
            "host",
            "port",
            "encryption",
            "verify_certificate",
            "username",
            "bulk_route",
        ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # The page may have been opened before an automatic pause. Compare with
        # what it showed, or saving something else would lift the pause.
        self.fields["mailouts_paused"].show_hidden_initial = True
        self._saved_server = self.instance.server  # _post_clean changes instance
        self.fields["password"].help_text = _secret_help(
            self.instance.password_encrypted
        )
        self.fields["webhook_secret"].help_text = _secret_help(
            self.instance.webhook_secret_encrypted
        )

    def _post_clean(self):
        super()._post_clean()
        provider, data = self.instance, self.cleaned_data
        needs_password = provider.kind == MailProvider.Kind.LETTERMINT or bool(
            provider.username
        )
        if data.get("password") or not needs_password:
            return
        if not provider.password_encrypted:
            self.add_error("password", _("Needed to log in to the server."))
        elif provider.server != self._saved_server:
            # Or it could be sent to a server it was never meant for.
            self.add_error("password", _("Type it again for the new server."))


@admin.register(MailProvider)
class MailProviderAdmin(admin.ModelAdmin):
    form = MailProviderForm
    list_display = [
        "name",
        "kind",
        "for_registrations",
        "for_mailouts",
        "allows_bulk",
        "mailouts_paused",
    ]
    readonly_fields = ["pause_reason", "webhook_address", "updated_at"]
    fieldsets = [
        (None, {"fields": ["name", "kind", "sender", "postal_address"]}),
        (
            _("Used for"),
            {
                "fields": [
                    "for_registrations",
                    "for_mailouts",
                    "allows_bulk",
                    "mailouts_paused",
                    "pause_reason",
                ]
            },
        ),
        (
            _("Mail server (SMTP)"),
            {
                "classes": ["mail-kind-smtp"],
                "fields": [
                    "host",
                    "port",
                    "encryption",
                    "verify_certificate",
                    "username",
                ],
            },
        ),
        (_("Login"), {"fields": ["password"]}),
        (
            "Lettermint",
            {
                "classes": ["mail-kind-lettermint"],
                "fields": ["bulk_route", "webhook_address", "webhook_secret"],
            },
        ),
        (_("Test"), {"fields": ["test_to", "updated_at"]}),
    ]

    class Media:
        js = ["notifications/mail_provider.js"]

    @admin.display(
        description=_("Webhook address"),
    )
    def webhook_address(self, obj):
        return f"{settings.FRONTEND_BASE_URL}/api/webhooks/lettermint/"

    def get_form(self, request, obj=None, **kwargs):
        kwargs["help_texts"] = {
            "webhook_address": _(
                "Add a webhook to this address in Lettermint to see bounces in the "
                "result of a mailout. Choose the events hard_bounced, failed, "
                "suppressed, spam_complaint and unsubscribed."
            )
        }
        return super().get_form(request, obj, **kwargs)

    def changelist_view(self, request, extra_context=None):
        if (
            not settings.DEMO_MODE
            and not MailProvider.objects.filter(for_registrations=True).exists()
        ):
            self.message_user(
                request,
                _("No provider is used for registration mail, so none is sent."),
                messages.WARNING,
            )
        if MailProvider.objects.filter(
            for_mailouts=True, mailouts_paused=True
        ).exists():
            self.message_user(
                request,
                _("Mailouts are paused. Open the provider to see why."),
                messages.WARNING,
            )
        return super().changelist_view(request, extra_context)

    def save_model(self, request, obj, form, change):
        if password := form.cleaned_data.get("password"):
            obj.set_password(password)
        if secret := form.cleaned_data.get("webhook_secret"):
            obj.set_webhook_secret(secret)
        if "mailouts_paused" not in form.changed_data:
            obj.mailouts_paused = form.initial.get("mailouts_paused", False)
        elif not obj.mailouts_paused:
            obj.pause_reason = ""
            obj.resumed_at = timezone.now()
        super().save_model(request, obj, form, change)
        if to := form.cleaned_data.get("test_to"):
            self._send_test(request, obj, to)

    def _send_test(self, request, provider, to):
        if settings.DEMO_MODE:
            self.message_user(
                request, _("No mail is sent in demo mode."), messages.WARNING
            )
            return
        try:
            sent = SmtpProvider(provider).send(
                to=to,
                subject=str(_("Test from Tryggare")),
                body=str(_("Mail through %(name)s works.") % {"name": provider.name}),
            )
        except Exception as exc:  # Whatever the server or the network says.
            error = _("Saved, but the test was not sent: %(error)s") % {"error": exc}
            if advice := _advice(exc, provider):
                error = f"{error.rstrip('.')}. {advice}"
            self.message_user(
                request,
                error,
                messages.ERROR,
            )
            return
        if sent:
            self.message_user(request, _("The test was sent to %(to)s.") % {"to": to})
        else:
            self.message_user(
                request,
                _("Saved, but the test was not sent: the send limit is reached."),
                messages.ERROR,
            )
