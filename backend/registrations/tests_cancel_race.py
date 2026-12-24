"""Cancellation against a payment that lands at the same moment, with real
concurrent transactions."""

import threading
import time
from datetime import timedelta
from decimal import Decimal

from django.db import connection, transaction
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from accounts.models import AdminUser
from checkins.models import AuditLog
from events.models import PromoCode

from .models import Payment, PaymentEvent, Registration
from .services import (
    InvalidPaymentTransition,
    cancel_registration,
    mark_payment_paid,
    record_payment_event,
)
from .tasks import sweep_unpaid_registrations
from .tests_mail_result import make_registration

S = Registration.Status


def expire(registration):
    Registration.objects.filter(pk=registration.pk).update(
        expires_at=timezone.now() - timedelta(minutes=1)
    )


def wait_until_blocked(timeout=10):
    """Returns once another connection waits for a lock this one holds."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with connection.cursor() as cursor:
            # Not pg_stat_activity: its snapshot is frozen inside a transaction.
            cursor.execute("SELECT count(*) FROM pg_locks WHERE NOT granted")
            if cursor.fetchone()[0]:
                return
        time.sleep(0.02)
    raise AssertionError("nothing was waiting for the lock")


def run_in_thread(function):
    outcome = {}

    def target():
        try:
            outcome["result"] = function()
        except Exception as exc:
            outcome["error"] = exc
        finally:
            connection.close()

    thread = threading.Thread(target=target)
    thread.start()
    return thread, outcome


class CancelRaceTests(TransactionTestCase):
    def setUp(self):
        self.staff = AdminUser.objects.create_superuser(username="boss", password="pw")
        self.registration, _token = make_registration(S.PENDING_PAYMENT)
        self.payment = self.registration.payment
        expire(self.registration)

    def test_sweep_does_not_cancel_a_registration_paid_meanwhile(self):
        with transaction.atomic():
            mark_payment_paid(self.payment, method="swish", marked_by=self.staff)
            # The sweep's query runs now, and still sees pending_payment.
            thread, outcome = run_in_thread(sweep_unpaid_registrations)
            wait_until_blocked()
        thread.join(timeout=10)

        self.assertNotIn("error", outcome)
        self.registration.refresh_from_db()
        self.payment.refresh_from_db()
        self.assertEqual(self.registration.status, S.CONFIRMED)
        self.assertEqual(self.payment.status, Payment.Status.PAID)
        self.assertFalse(
            AuditLog.objects.filter(action="registration_cancelled").exists()
        )

    def test_payment_is_refused_when_the_cancellation_wins(self):
        # Partly paid: the Payment itself stays open when the registration is
        # cancelled, so only the registration's own status can refuse it.
        record_payment_event(
            self.payment,
            kind=PaymentEvent.Kind.RECEIVED,
            amount=Decimal("50.00"),
            created_by=self.staff,
        )
        stale = Payment.objects.select_related("registration").get(pk=self.payment.pk)
        with transaction.atomic():
            cancel_registration(self.registration)
            thread, outcome = run_in_thread(
                lambda: mark_payment_paid(stale, method="swish", marked_by=self.staff)
            )
            wait_until_blocked()
        thread.join(timeout=10)

        self.assertIsInstance(outcome.get("error"), InvalidPaymentTransition)
        self.assertEqual(PaymentEvent.objects.count(), 1)
        self.registration.refresh_from_db()
        self.assertEqual(self.registration.status, S.CANCELLED)

    def test_two_sweeps_cancel_once(self):
        promo = PromoCode.objects.create(
            event=self.registration.event,
            code="HALF",
            discount_type="percent",
            discount_value=50,
            uses_count=2,
        )
        Registration.objects.update(promo_code=promo)
        with transaction.atomic():
            sweep_unpaid_registrations()
            thread, outcome = run_in_thread(sweep_unpaid_registrations)
            wait_until_blocked()
        thread.join(timeout=10)

        self.assertNotIn("error", outcome)
        promo.refresh_from_db()
        self.assertEqual(promo.uses_count, 1)
        self.assertEqual(
            AuditLog.objects.filter(action="registration_cancelled").count(), 1
        )


class CancelTests(TestCase):
    def test_sweep_cancels_partly_paid_and_audits(self):
        staff = AdminUser.objects.create_superuser(username="boss", password="pw")
        registration, _token = make_registration(S.PENDING_PAYMENT)
        record_payment_event(
            registration.payment,
            kind=PaymentEvent.Kind.RECEIVED,
            amount=Decimal("50.00"),
            created_by=staff,
        )
        expire(registration)
        sweep_unpaid_registrations()
        registration.refresh_from_db()
        self.assertEqual(registration.status, S.CANCELLED)
        self.assertEqual(
            Payment.objects.get(registration=registration).status,
            Payment.Status.PARTIALLY_PAID,
        )
        entry = AuditLog.objects.get(action="registration_cancelled")
        self.assertIsNone(entry.user)
        self.assertEqual(entry.details["reason"], "unpaid")

    def test_sweep_leaves_a_settled_balance_to_staff(self):
        registration, _token = make_registration(S.PENDING_PAYMENT, amount="0.00")
        expire(registration)
        sweep_unpaid_registrations()
        registration.refresh_from_db()
        self.assertEqual(registration.status, S.PENDING_PAYMENT)

    def test_staff_cancellation_is_audited_once(self):
        staff = AdminUser.objects.create_superuser(username="boss", password="pw")
        self.client.force_login(staff)
        registration, _token = make_registration(S.CONFIRMED)
        for _attempt in range(2):
            self.client.post(
                reverse("admin:registrations_registration_changelist"),
                {
                    "action": "cancel_registrations",
                    "_selected_action": [str(registration.id)],
                },
            )
        registration.refresh_from_db()
        self.assertEqual(registration.status, S.CANCELLED)
        entry = AuditLog.objects.get(action="registration_cancelled")
        self.assertEqual(entry.user, staff)
        self.assertEqual(entry.details["reason"], "staff")
