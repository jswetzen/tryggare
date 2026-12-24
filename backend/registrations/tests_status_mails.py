"""Mails on a change of status, and the language and addresses they go to."""

from datetime import timedelta

from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AdminUser
from events.models import Event
from families.dsar import scrub_family
from families.models import Family, Parent
from notifications.emails import send_transactional_email

from .emails import send_confirmation_email
from .models import Registration
from .tasks import sweep_unpaid_registrations
from .tests_cancel_race import expire
from .tests_mail_result import OVER_BUDGET, SMTP, make_registration

S = Registration.Status


def make_verified(status=S.PENDING_PAYMENT, **fields):
    registration, token = make_registration(status)
    fields.setdefault("verified_at", timezone.now())
    Registration.objects.filter(pk=registration.pk).update(**fields)
    registration.refresh_from_db()
    return registration


@SMTP
class StatusMailTests(TestCase):
    def setUp(self):
        cache.clear()
        self.staff = AdminUser.objects.create_superuser(username="boss", password="pw")
        self.client.force_login(self.staff)

    def _action(self, name, *registrations):
        return self.client.post(
            reverse("admin:registrations_registration_changelist"),
            {"action": name, "_selected_action": [str(r.id) for r in registrations]},
            follow=False,
        )

    def test_under_review_mail_does_not_say_why(self):
        other = Family.objects.create(last_name="Hemlig")
        Parent.objects.create(
            family=other, first_name="Eva", last_name="Hemlig", email="a@example.com"
        )
        registration, token = make_registration(S.PENDING_VERIFICATION, amount=None)
        Registration.objects.update(contact_email="a@example.com", locale="en")
        response = APIClient().get(f"/api/registrations/verify/{token}/")
        self.assertEqual(response.data["status"], "pending_review")
        self.assertIs(response.data["email_sent"], True)
        sent = mail.outbox[0]
        self.assertIn("review your registration", sent.body)
        self.assertIn(registration.reference_code, sent.body)
        for leak in ("Hemlig", "Eva", "famil"):
            self.assertNotIn(leak, sent.body)

    def test_unpaid_sweep_mails_in_the_guardians_language(self):
        for locale, expected in (("sv", "avbokats"), ("en", "has been cancelled")):
            with self.subTest(locale=locale):
                mail.outbox.clear()
                registration = make_verified(locale=locale)
                expire(registration)
                sweep_unpaid_registrations()
                sweep_unpaid_registrations()
                self.assertEqual(len(mail.outbox), 1)
                self.assertIn(expected, mail.outbox[0].body)
                self.assertNotIn("refund", mail.outbox[0].body)
                self.assertNotIn("terbetal", mail.outbox[0].body)

    def test_failed_mail_does_not_undo_the_cancellation(self):
        registration = make_verified()
        expire(registration)
        with OVER_BUDGET:
            sweep_unpaid_registrations()
        registration.refresh_from_db()
        self.assertEqual(registration.status, S.CANCELLED)

    def test_staff_cancellation_mails_whatever_language_staff_use(self):
        registration = make_verified(S.CONFIRMED, locale="sv")
        self.client.post(
            reverse("admin:registrations_registration_changelist"),
            {
                "action": "cancel_registrations",
                "_selected_action": [str(registration.id)],
            },
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("Arrangören har avbokat", mail.outbox[0].body)

    def test_no_cancellation_mail_when_none_is_due(self):
        unverified = make_verified(S.PENDING_VERIFICATION, verified_at=None)
        over = make_verified(S.CONFIRMED)
        yesterday = timezone.localdate() - timedelta(days=1)
        Event.objects.filter(pk=over.event_id).update(
            start_date=yesterday, end_date=yesterday
        )
        with OVER_BUDGET:
            self._action("cancel_registrations", unverified, over)
        for registration in (unverified, over):
            registration.refresh_from_db()
            self.assertEqual(registration.status, S.CANCELLED)
        self.assertEqual(mail.outbox, [])

    def test_review_rejection_sends_nothing(self):
        registration = make_verified(S.PENDING_REVIEW)
        self._action("resolve_pending_review_reject", registration)
        registration.refresh_from_db()
        self.assertEqual(registration.status, S.CANCELLED)
        self.assertEqual(mail.outbox, [])

    def test_anonymised_people_are_never_mailed(self):
        registration = make_verified(S.CONFIRMED)
        scrub_family(registration.family)
        # Guarded twice: by the family, and by the placeholder address.
        self.assertIs(send_confirmation_email(registration), False)
        registration.refresh_from_db()
        self.assertIs(
            send_transactional_email(registration.contact_email, "s", "b"), False
        )
        self.assertEqual(mail.outbox, [])

    def test_submission_stores_the_language_of_the_page(self):
        event = make_registration()[0].event
        for language, expected in (("sv", "sv"), ("en", "en"), ("de", "en")):
            with self.subTest(language=language):
                client = APIClient()
                client.cookies["django_language"] = language
                email = f"{language}@example.com"
                response = client.post(
                    "/api/registrations/",
                    {
                        "event": str(event.id),
                        "contact_email": email,
                        "parents": [
                            {
                                "first_name": "Anna",
                                "phone": "070-123 45 67",
                                "relationship_type": "Mother",
                                "email": email,
                            }
                        ],
                        "children": [],
                    },
                    format="json",
                )
                self.assertEqual(response.status_code, 201, response.data)
                registration = Registration.objects.get(contact_email=email)
                self.assertEqual(registration.locale, expected)
