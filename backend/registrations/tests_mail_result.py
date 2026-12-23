"""What a mail that never left looks like to guardians and staff: dropped by the
send budget, by an unconfigured deployment, or by the relay."""

from decimal import Decimal
from unittest.mock import patch

from django.contrib.messages import get_messages
from django.core import mail
from django.core.cache import cache
from django.core.management import CommandError, call_command
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AdminUser
from events.models import Event
from families.models import Family

from .emails import send_confirmation_email
from .models import Payment, Registration
from .tokens import generate_verification_token, hash_token

SMTP = override_settings(
    DEMO_MODE=False,
    EMAIL_HOST="smtp.example.com",
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
)
OVER_BUDGET = override_settings(EMAIL_SEND_BUDGET_MAX=0)


def make_registration(status=Registration.Status.PENDING_PAYMENT, *, amount="200.00"):
    today = timezone.localdate()
    event = Event.objects.create(
        name="Camp",
        start_date=today,
        end_date=today,
        registration_opens_at=timezone.now() - timezone.timedelta(days=1),
    )
    token = generate_verification_token()
    registration = Registration.objects.create(
        event=event,
        family=Family.objects.create(last_name="Berg"),
        contact_email="guardian@example.com",
        verification_token_hash=hash_token(token),
        status=status,
    )
    if amount is not None:
        Payment.objects.create(registration=registration, amount=Decimal(amount))
    return registration, token


@SMTP
class SendResultTests(TestCase):
    def test_sent(self):
        registration, _token = make_registration()
        self.assertIs(send_confirmation_email(registration), True)
        self.assertEqual(len(mail.outbox), 1)

    @OVER_BUDGET
    def test_over_budget_is_not_sent(self):
        registration, _token = make_registration()
        self.assertIs(send_confirmation_email(registration), False)
        self.assertEqual(mail.outbox, [])

    @override_settings(EMAIL_HOST="")
    def test_unconfigured_deployment_is_not_sent(self):
        registration, _token = make_registration()
        self.assertIs(send_confirmation_email(registration), False)

    def test_a_provider_that_returns_none_is_not_sent(self):
        registration, _token = make_registration()
        with patch("notifications.emails.get_provider") as get_provider:
            get_provider.return_value.send.return_value = None
            self.assertIs(send_confirmation_email(registration), False)

    @OVER_BUDGET
    def test_test_email_command_fails_loudly(self):
        with self.assertRaises(CommandError):
            call_command("send_test_email", "staff@example.com")


@SMTP
class GuardianSeesUnsentMailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def _submit(self, event):
        return self.client.post(
            "/api/registrations/",
            {
                "event": str(event.id),
                "contact_email": "guardian@example.com",
                "parents": [
                    {
                        "first_name": "Anna",
                        "phone": "070-123 45 67",
                        "relationship_type": "Mother",
                        "email": "guardian@example.com",
                    }
                ],
                "children": [],
            },
            format="json",
        )

    def test_failed_send_does_not_start_the_resend_cooldown(self):
        event = make_registration()[0].event
        with OVER_BUDGET:
            first = self._submit(event)
        self.assertEqual(first.status_code, 201, first.data)
        self.assertIs(first.data["email_sent"], False)
        self.assertNotIn("check your email", first.data["message"])

        # Straight away: no ten-minute "already sent" answer.
        with OVER_BUDGET:
            second = self._submit(event)
        self.assertIs(second.data["email_sent"], False)
        self.assertNotIn("We've sent", second.data["message"])

        third = self._submit(event)
        self.assertIs(third.data["email_sent"], True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn("email_sent", self._submit(event).data)

    @OVER_BUDGET
    def test_verify_reports_unsent_mail(self):
        _registration, token = make_registration(
            Registration.Status.PENDING_VERIFICATION, amount=None
        )
        response = self.client.get(f"/api/registrations/verify/{token}/")
        self.assertEqual(response.data["status"], "confirmed")
        self.assertIs(response.data["email_sent"], False)


@SMTP
class StaffSeeUnsentMailTests(TestCase):
    def setUp(self):
        self.staff = AdminUser.objects.create_superuser(username="boss", password="pw")

    def _action(self, name, registration):
        # A fresh client: messages of earlier, never rendered pages pile up.
        self.client = self.client_class()
        self.client.force_login(self.staff)
        response = self.client.post(
            reverse("admin:registrations_registration_changelist"),
            {"action": name, "_selected_action": [str(registration.id)]},
        )
        return [str(m) for m in get_messages(response.wsgi_request)]

    def test_admin_actions_warn_only_when_unsent(self):
        S = Registration.Status
        for action, status, amount in (
            ("mark_paid_swish", S.PENDING_PAYMENT, "200.00"),
            ("confirm_despite_balance", S.PENDING_PAYMENT, "200.00"),
            ("resolve_pending_review_confirm", S.PENDING_REVIEW, None),
        ):
            with self.subTest(action=action):
                registration, _token = make_registration(status, amount=amount)
                with OVER_BUDGET:
                    shown = self._action(action, registration)
                self.assertTrue(any("could not be sent" in m for m in shown), shown)
                registration.refresh_from_db()
                self.assertEqual(registration.status, S.CONFIRMED)

                registration, _token = make_registration(status, amount=amount)
                shown = self._action(action, registration)
                self.assertFalse(any("could not be sent" in m for m in shown), shown)

    def test_check_in_screen_payment_reports_unsent_mail(self):
        for path in ("mark-paid", "confirm-despite-balance"):
            with self.subTest(path=path), OVER_BUDGET:
                self.client.force_login(self.staff)
                registration, _token = make_registration()
                response = self.client.post(
                    f"/api/registrations/{registration.id}/{path}/",
                    {"method": "swish"},
                )
                self.assertEqual(response.status_code, 200, response.content)
                self.assertIs(response.json()["email_sent"], False)
