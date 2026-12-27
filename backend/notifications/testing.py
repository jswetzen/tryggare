"""For tests that send mail."""

from django.test import override_settings

from .models import MailProvider


def mail_provider(**fields) -> MailProvider:
    fields = {
        "name": "Test",
        "host": "smtp.example.com",
        "sender": "info@example.com",
        "postal_address": "Lägret\nVägen 1, 123 45 Orten",
        "for_registrations": True,
        "for_mailouts": True,
        **fields,
    }
    return MailProvider.objects.create(**fields)


def with_mail(**fields):
    """Class decorator: mail lands in mail.outbox, through a provider."""

    def decorate(cls):
        set_up = cls.setUp

        def setUp(self):
            self.mail_provider = mail_provider(**fields)
            set_up(self)

        cls.setUp = setUp
        return override_settings(
            DEMO_MODE=False,
            EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
        )(cls)

    return decorate
