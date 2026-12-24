"""The payment deadline guardians are told, and the one reminder before it."""

import threading
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AdminUser
from events.models import Event
from notifications.models import EmailSendLog

from .emails import send_payment_instructions_email
from .models import Payment, Registration
from .services import mark_payment_paid
from .tasks import run_registration_sweeps, send_payment_reminders
from .tests_cancel_race import run_in_thread, wait_until_blocked
from .tests_mail_result import SMTP, make_registration
from .tests_status_mails import make_verified

S = Registration.Status


def due(hours_left=40, **fields):
    return make_verified(
        expires_at=timezone.now() + timedelta(hours=hours_left), **fields
    )


@SMTP
class PaymentDeadlineTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_mail_states_the_deadline_in_swedish_time(self):
        # 22:30 UTC in winter is 23:30 in Sweden; in summer it is past midnight.
        for utc, sv, en in (
            (datetime(2027, 1, 9, 22, 30), "9 januari 2027 kl. 23:30", "9 January"),
            (datetime(2027, 7, 9, 22, 30), "10 juli 2027 kl. 00:30", "10 July"),
        ):
            for locale, expected in (("sv", sv), ("en", en)):
                with (
                    self.subTest(utc=utc, locale=locale),
                    timezone.override("America/New_York"),
                ):
                    mail.outbox.clear()
                    registration = make_verified(
                        locale=locale, expires_at=utc.replace(tzinfo=dt_timezone.utc)
                    )
                    send_payment_instructions_email(registration)
                    self.assertIn(expected, mail.outbox[0].body)

    def test_status_page_gets_the_deadline_only_while_waiting(self):
        registration = due()
        url = "/api/registrations/payment-status/"
        query = {
            "reference_code": registration.reference_code,
            "contact_email": registration.contact_email,
        }
        self.assertEqual(
            APIClient().post(url, query).data["payment_deadline"],
            registration.expires_at,
        )
        Registration.objects.update(status=S.CONFIRMED)
        self.assertIsNone(APIClient().post(url, query).data["payment_deadline"])

    def test_verify_answers_with_the_deadline(self):
        registration, token = make_registration(S.PENDING_VERIFICATION, amount=None)
        Event.objects.filter(pk=registration.event_id).update(price=100)
        # calculate_total charges per ticket, so give the family one.
        from events.models import EventTicket
        from families.models import Child

        child = Child.objects.create(family=registration.family, first_name="Kim")
        EventTicket.objects.create(
            attendee=child, event_id=registration.event_id, registration=registration
        )
        response = APIClient().get(f"/api/registrations/verify/{token}/")
        self.assertEqual(response.data["status"], "pending_payment")
        self.assertIsNotNone(response.data["payment_deadline"])


@SMTP
class PaymentReminderTests(TestCase):
    def test_sent_once_with_amount_and_deadline(self):
        registration = due(locale="sv")
        run_registration_sweeps()
        run_registration_sweeps()
        self.assertEqual(len(mail.outbox), 1)
        body = mail.outbox[0].body
        self.assertIn("200.00 SEK", body)
        self.assertIn("Betala senast", body)
        self.assertIn(registration.reference_code, body)
        registration.refresh_from_db()
        self.assertIsNotNone(registration.payment_reminder_sent_at)

    def test_only_within_the_window(self):
        for hours_left in (72, 5, -1):
            due(hours_left)
        send_payment_reminders()
        self.assertEqual(mail.outbox, [])

    def test_not_when_nothing_is_owed_or_the_event_is_over(self):
        settled = due()
        Payment.objects.filter(registration=settled).update(amount=0)
        over = due()
        yesterday = timezone.localdate() - timedelta(days=1)
        Event.objects.filter(pk=over.event_id).update(
            start_date=yesterday, end_date=yesterday
        )
        due(status=S.CONFIRMED)
        send_payment_reminders()
        self.assertEqual(mail.outbox, [])
        self.assertFalse(
            Registration.objects.filter(payment_reminder_sent_at__isnull=False)
        )

    def test_failed_send_is_tried_again_and_does_not_stop_the_rest(self):
        due(30, contact_email="bad@example.com")
        due(40, contact_email="good@example.com")
        from notifications.providers import SmtpProvider

        real_send = SmtpProvider.send

        def flaky(provider, to, subject, body):
            if to.startswith("bad"):
                raise OSError("relay unavailable")
            return real_send(provider, to, subject, body)

        with patch.object(SmtpProvider, "send", flaky):
            send_payment_reminders()
        self.assertEqual([m.to for m in mail.outbox], [["good@example.com"]])
        send_payment_reminders()
        self.assertEqual(
            [m.to for m in mail.outbox], [["good@example.com"], ["bad@example.com"]]
        )

    @override_settings(EMAIL_SEND_BUDGET_MAX=8)
    def test_leaves_budget_for_mail_someone_waits_for(self):
        for _i in range(5):
            EmailSendLog.objects.create()
        due()
        due()
        send_payment_reminders()
        self.assertEqual(len(mail.outbox), 1)

    @override_settings(EMAIL_HOST="")
    def test_skipped_when_email_is_not_configured(self):
        registration = due()
        send_payment_reminders()
        registration.refresh_from_db()
        self.assertIsNone(registration.payment_reminder_sent_at)


@SMTP
class PaymentReminderRaceTests(TransactionTestCase):
    def test_two_workers_send_one_reminder(self):
        due()
        with transaction.atomic():
            send_payment_reminders()
            thread, outcome = run_in_thread(send_payment_reminders)
            wait_until_blocked()
        thread.join(timeout=10)
        self.assertNotIn("error", outcome)
        self.assertEqual(len(mail.outbox), 1)

    def test_many_workers_at_once_send_one_reminder_each(self):
        for _i in range(3):
            due()
        barrier = threading.Barrier(4)

        def worker():
            barrier.wait(timeout=5)
            send_payment_reminders()

        runs = [run_in_thread(worker) for _i in range(4)]
        for thread, _outcome in runs:
            thread.join(timeout=15)
        self.assertEqual([o for _t, o in runs if "error" in o], [])
        self.assertEqual(len(mail.outbox), 3)

    def test_claim_is_committed_before_the_mail_goes_out(self):
        registration = due()
        seen = []

        def look(*args):
            def other_connection():
                return Registration.objects.get(
                    pk=registration.pk
                ).payment_reminder_sent_at

            thread, outcome = run_in_thread(other_connection)
            thread.join(timeout=10)
            seen.append(outcome.get("result"))
            return True

        with patch("notifications.providers.SmtpProvider.send", look):
            send_payment_reminders()
        self.assertFalse(connection.in_atomic_block)
        self.assertEqual(len(seen), 1)
        self.assertIsNotNone(seen[0])

    def test_no_reminder_for_a_registration_paid_meanwhile(self):
        staff = AdminUser.objects.create_superuser(username="boss", password="pw")
        registration = due()
        with transaction.atomic():
            mark_payment_paid(registration.payment, method="swish", marked_by=staff)
            mail.outbox.clear()  # the confirmation
            thread, outcome = run_in_thread(send_payment_reminders)
            wait_until_blocked()
        thread.join(timeout=10)
        self.assertNotIn("error", outcome)
        self.assertEqual(mail.outbox, [])
