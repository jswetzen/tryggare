"""Mail providers: seeded once, secrets kept, one per purpose."""

from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse

from accounts.models import AdminUser
from accounts.roles import ADMINISTRATOR, grant

from .models import MailProvider
from .secrets import SecretUnreadable
from .seeding import seed_mail_provider
from .testing import mail_provider

ENVIRONMENT = override_settings(
    DEMO_MODE=False,
    EMAIL_DISABLED_ACK=False,
    EMAIL_HOST="smtp.example.com",
    EMAIL_PORT=2525,
    EMAIL_HOST_USER="u",
    EMAIL_HOST_PASSWORD="hemligt",
    EMAIL_USE_TLS=False,
    EMAIL_ALLOWS_BULK=True,
    DEFAULT_FROM_EMAIL="info@example.com",
)


def seed():
    seed_mail_provider(using="default")


@ENVIRONMENT
class SeedingTests(TestCase):
    def test_once_and_then_the_admin_decides(self):
        seed()
        provider = MailProvider.objects.get()
        with patch("notifications.models.get_connection") as get_connection:
            provider.connection()
        used = get_connection.call_args.kwargs
        self.assertEqual(
            (used["host"], used["port"], used["username"], used["password"]),
            ("smtp.example.com", 2525, "u", "hemligt"),
        )
        self.assertFalse(used["use_tls"])
        self.assertTrue(
            provider.for_registrations
            and provider.for_mailouts
            and provider.allows_bulk
        )
        MailProvider.objects.update(host="changed.example.com", allows_bulk=False)
        seed()
        provider = MailProvider.objects.get()
        self.assertEqual(provider.host, "changed.example.com")
        self.assertFalse(provider.allows_bulk)

    @override_settings(EMAIL_HOST="smtp.lettermint.co")
    def test_lettermint_is_recognised(self):
        seed()
        self.assertEqual(MailProvider.objects.get().kind, "lettermint")

    @override_settings(EMAIL_HOST="")
    def test_nothing_to_seed_from_starts_but_says_so(self):
        with self.assertLogs("notifications.seeding", "ERROR"):
            seed()
        self.assertFalse(MailProvider.objects.exists())
        with override_settings(EMAIL_DISABLED_ACK=True):
            with self.assertNoLogs("notifications.seeding", "ERROR"):
                seed()


class ModelTests(TestCase):
    def test_one_per_purpose(self):
        first = mail_provider(name="A")
        second = mail_provider(name="B", for_registrations=False)
        first.refresh_from_db()
        self.assertTrue(first.for_registrations)
        self.assertFalse(first.for_mailouts)
        self.assertTrue(second.for_mailouts)
        with self.assertRaises(IntegrityError), transaction.atomic():
            MailProvider.objects.update(for_mailouts=True)

    def test_a_new_secret_key_makes_the_password_unreadable(self):
        provider = mail_provider(username="u")
        provider.set_password("hemligt")
        provider.save()
        provider.refresh_from_db()
        self.assertNotIn(b"hemligt", bytes(provider.password_encrypted))
        with (
            override_settings(SECRET_KEY="another"),
            self.assertRaises(SecretUnreadable),
        ):
            provider.connection()


@override_settings(
    DEMO_MODE=False,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    STORAGES={
        **settings.STORAGES,
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
class AdminTests(TestCase):
    def setUp(self):
        self.client.force_login(
            AdminUser.objects.create_superuser(username="boss", password="pw")
        )

    def save(self, provider=None, **fields):
        fields = {
            "name": "Server",
            "kind": "smtp",
            "sender": "Lägret <info@example.com>",
            "for_registrations": "on",
            "host": "smtp.example.com",
            "port": "587",
            "use_tls": "on",
            "username": "u",
            "bulk_route": "broadcast",
            **fields,
        }
        url = (
            reverse("admin:notifications_mailprovider_change", args=[provider.pk])
            if provider
            else reverse("admin:notifications_mailprovider_add")
        )
        return self.client.post(
            url, {k: v for k, v in fields.items() if v is not None}, follow=True
        )

    def errors(self, response):
        return set(response.context["adminform"].form.errors)

    def test_secrets_are_kept_and_never_shown(self):
        self.save(password="hemligt")
        provider = MailProvider.objects.get()
        page = self.client.get(
            reverse("admin:notifications_mailprovider_change", args=[provider.pk])
        )
        self.assertNotContains(page, "hemligt")
        before = bytes(provider.password_encrypted)
        self.save(provider, name="Nytt namn")
        provider.refresh_from_db()
        self.assertEqual(provider.name, "Nytt namn")
        self.assertEqual(bytes(provider.password_encrypted), before)

    def test_a_password_is_not_sent_to_another_server(self):
        self.save(password="hemligt")
        provider = MailProvider.objects.get()
        for change in ({"host": "evil.example.com"}, {"kind": "lettermint"}):
            self.assertEqual(self.errors(self.save(provider, **change)), {"password"})
        self.save(provider, host="new.example.com", password="nytt")
        provider.refresh_from_db()
        self.assertEqual(provider.host, "new.example.com")

    def test_a_new_provider_takes_over_the_mailouts(self):
        old = mail_provider()
        self.save(
            kind="lettermint",
            password="token",
            for_registrations=None,
            for_mailouts="on",
            allows_bulk="on",
        )
        old.refresh_from_db()
        self.assertTrue(old.for_registrations)
        self.assertFalse(old.for_mailouts)
        self.assertEqual(MailProvider.objects.get(for_mailouts=True).kind, "lettermint")

    def test_what_is_refused(self):
        for fields, field in (
            ({"password": None}, "password"),
            ({"kind": "lettermint", "username": ""}, "password"),
            ({"host": "", "password": "x"}, "host"),
            ({"sender": "nobody", "password": "x"}, "sender"),
            (
                {"host": "smtp.simply.com", "allows_bulk": "on", "password": "x"},
                "allows_bulk",
            ),
        ):
            with self.subTest(fields):
                self.assertEqual(self.errors(self.save(**fields)), {field})
        self.assertFalse(MailProvider.objects.exists())

    def test_the_test_mail(self):
        self.save(password="x", test_to="me@example.com")
        self.assertEqual(mail.outbox[0].to, ["me@example.com"])
        self.assertEqual(mail.outbox[0].from_email, "Lägret <info@example.com>")
        with patch(
            "django.core.mail.backends.locmem.EmailBackend.send_messages",
            side_effect=OSError("connection refused"),
        ):
            response = self.save(MailProvider.objects.get(), test_to="me@example.com")
        self.assertContains(response, "connection refused")

    def test_the_list_warns_when_no_registration_mail_is_sent(self):
        url = reverse("admin:notifications_mailprovider_changelist")
        with self.settings(LANGUAGE_CODE="en"):
            self.assertEqual(len(self.client.get(url).context["messages"]), 1)
            mail_provider()
            self.assertEqual(len(self.client.get(url).context["messages"]), 0)

    def test_only_superusers(self):
        admin = AdminUser.objects.create_user(username="adm", is_staff=True)
        grant(admin, ADMINISTRATOR)
        self.client.force_login(admin)
        url = reverse("admin:notifications_mailprovider_changelist")
        self.assertEqual(self.client.get(url).status_code, 403)
