"""Test mode: nothing leaves except to the listed addresses, and nothing that
was captured is shown as sent."""

from datetime import timedelta
from io import StringIO

from django.core import mail
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import AdminUser
from events.models import Event
from mailouts.models import Mailout, MailoutRecipient
from mailouts.sending import run_mailouts
from mailouts.tests import MailoutTestCase

from . import testmode
from .emails import send_transactional_email
from .models import CapturedMail, EmailSendLog, MailTestMode
from .seeding import seed_mail_provider
from .testing import with_mail


def test_mode(*addresses, enabled=True):
    return MailTestMode.objects.create(enabled=enabled, addresses="\n".join(addresses))


test_mode.__test__ = False


@with_mail()
class RegistrationMailTests(TestCase):
    def setUp(self):
        pass

    def send(self, to="eva@example.com"):
        return send_transactional_email(to, "Hej", "Text")

    def test_only_the_listed_get_mail(self):
        test_mode("Jag@Example.com", "")
        self.assertTrue(self.send())
        self.assertTrue(self.send("jag@example.com"))
        self.assertEqual([m.to for m in mail.outbox], [["jag@example.com"]])
        captured = CapturedMail.objects.get()
        self.assertEqual((captured.to, captured.body), ("eva@example.com", "Text"))
        # What was not sent uses up nothing.
        self.assertEqual(EmailSendLog.objects.count(), 1)

    def test_an_empty_list_sends_nothing(self):
        test_mode()
        self.send()
        self.assertEqual(mail.outbox, [])

    def test_off_sends_as_usual(self):
        test_mode("jag@example.com", enabled=False)
        self.send()
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(CapturedMail.objects.exists())

    @override_settings(DEMO_MODE=True)
    def test_the_demo_sends_nothing_whatever_the_list_says(self):
        test_mode("jag@example.com", enabled=False)
        self.assertTrue(self.send("jag@example.com"))
        self.assertEqual(mail.outbox, [])
        self.assertEqual(CapturedMail.objects.count(), 1)

    def test_is_kept_for_a_week_and_forgotten_on_erasure(self):
        test_mode()
        self.send()
        self.send("ola@example.com")
        testmode.purge()
        self.assertEqual(CapturedMail.objects.count(), 2)
        testmode.forget({"EVA@example.com"})
        self.assertEqual(CapturedMail.objects.get().to, "ola@example.com")
        CapturedMail.objects.update(captured_at=timezone.now() - timedelta(days=8))
        testmode.purge()
        self.assertFalse(CapturedMail.objects.exists())

    def test_the_command_does_not_say_it_was_sent(self):
        test_mode()
        with self.assertRaisesMessage(CommandError, "nothing was sent"):
            call_command("send_test_email", "eva@example.com", stdout=StringIO())

    def test_the_public_notice_names_no_address(self):
        url = "/api/mail-test-mode/"
        self.assertEqual(self.client.get(url).json(), {"on": False, "addresses": 0})
        test_mode("jag@example.com")
        self.assertEqual(self.client.get(url).json(), {"on": True, "addresses": 1})

    @override_settings(EMAIL_TEST_MODE=True, EMAIL_TEST_ADDRESSES=["jag@example.com"])
    def test_seeded_once_and_then_the_admin_decides(self):
        seed_mail_provider(using="default")
        self.assertEqual(testmode.addresses(), {"jag@example.com"})
        MailTestMode.objects.update(enabled=False)
        seed_mail_provider(using="default")
        self.assertFalse(testmode.is_on())


@with_mail(allows_bulk=True)
class MailoutTests(MailoutTestCase):
    def test_a_captured_mail_is_never_counted_as_sent(self):
        self.registered("Eva")
        self.registered("Ola")
        test_mode("eva@example.com")
        mailout = self.draft()
        self.assertEqual(
            self.post(mailout, "test", {"to": "ola@example.com"}).data,
            {"sent": False, "captured": True},
        )
        CapturedMail.objects.all().delete()
        self.assertEqual(self.send(mailout).status_code, 202)
        run_mailouts()
        status = dict(mailout.recipients.values_list("email", "status"))
        self.assertEqual(
            status,
            {
                "eva@example.com": MailoutRecipient.Status.SENT,
                "ola@example.com": MailoutRecipient.Status.CAPTURED,
            },
        )
        self.assertEqual([m.to for m in mail.outbox], [["eva@example.com"]])
        self.assertTrue(CapturedMail.objects.get().mailout)
        results = self.api.get(f"/api/mailouts/{mailout.pk}/").data["results"]
        self.assertEqual(results, {"sent": 1, "captured": 1})
        # Turning it off does not send what was captured.
        MailTestMode.objects.update(enabled=False)
        run_mailouts()
        self.assertEqual(len(mail.outbox), 1)


@with_mail(allows_bulk=True)
class AdminTests(TestCase):
    def setUp(self):
        self.client.force_login(
            AdminUser.objects.create_superuser("chef", password="x")
        )
        self.url = reverse("admin:notifications_mailtestmode_change", args=[1])

    def save(self, **fields):
        return self.client.post(self.url, fields, follow=True)

    def test_there_is_one_and_the_list_leads_to_it(self):
        listing = reverse("admin:notifications_mailtestmode_changelist")
        self.assertRedirects(self.client.get(listing), self.url)
        self.save(enabled="on", addresses="jag@example.com\ndu@example.com")
        self.assertEqual(testmode.addresses(), {"jag@example.com", "du@example.com"})
        self.assertContains(self.save(enabled="on", addresses="jag"), "jag")
        self.assertEqual(len(testmode.addresses()), 2)

    def test_cannot_be_turned_off_in_the_middle_of_a_mailout(self):
        test_mode()
        today = timezone.localdate()
        event = Event.objects.create(name="Lägret", start_date=today, end_date=today)
        Mailout.objects.create(event=event, status=Mailout.Status.SENDING)
        self.save(addresses="")
        self.assertTrue(testmode.is_on())
        Mailout.objects.update(status=Mailout.Status.STOPPED)
        self.save(addresses="")
        self.assertFalse(testmode.is_on())

    def test_the_providers_test_says_that_it_was_captured(self):
        test_mode()
        provider = self.mail_provider
        page = self.client.post(
            reverse("admin:notifications_mailprovider_change", args=[provider.pk]),
            {
                "name": "Test",
                "kind": "smtp",
                "sender": "info@example.com",
                "postal_address": "Vägen 1",
                "host": "smtp.example.com",
                "port": 587,
                "encryption": "starttls",
                "test_to": "eva@example.com",
            },
            follow=True,
        )
        shown = [str(m) for m in page.context["messages"]]
        self.assertTrue(any("eva@example.com" in m for m in shown), shown)
        self.assertEqual(mail.outbox, [])

    def test_captured_mail_can_be_read_but_not_written(self):
        testmode.capture("eva@example.com", "Hej", "Länken")
        captured = CapturedMail.objects.get()
        page = reverse("admin:notifications_capturedmail_change", args=[captured.pk])
        self.assertContains(self.client.get(page), "Länken")
        self.assertEqual(self.client.post(page, {"subject": "x"}).status_code, 403)

    def test_only_for_superusers(self):
        self.client.force_login(
            AdminUser.objects.create_user("koord", password="x", is_staff=True)
        )
        for name in ("mailtestmode", "capturedmail"):
            page = reverse(f"admin:notifications_{name}_changelist")
            self.assertEqual(self.client.get(page).status_code, 403)
