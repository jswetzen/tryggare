"""What anonymisation and export must cover: a marker string is planted in
every place that holds a family's personal data, then looked for."""

import json
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO

from django.contrib.auth import get_user_model
from django.core import serializers as core_serializers
from django.core.cache import cache
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.roles import COORDINATOR, grant
from checkins.models import AuditLog, CheckInRecord
from events.models import Event, EventTicket, Extra, Session, SessionTicket
from families.dsar import (
    build_family_export,
    family_export_to_csv,
    scrub_family,
    scrub_family_audit_logs,
)
from families.models import Child, Family, Parent
from imports.models import ImportRun, ImportSource
from registrations.models import (
    Payment,
    PaymentEvent,
    Registration,
    RegistrationExtra,
)

MARK = "Zzyzx"
IP = "203.0.113.9"


def make_full_family(staff, mark=MARK, *, event=None):
    """A family with data in every table that can hold some."""
    event = event or Event.objects.create(
        name="Camp", start_date=date(2020, 1, 1), end_date=date(2020, 1, 2)
    )
    session = Session.objects.create(
        name="Morning",
        event=event,
        start_time="2020-01-01T09:00:00Z",
        end_time="2020-01-01T12:00:00Z",
    )
    family = Family.objects.create(last_name=mark, external_booking_id=f"{mark}-1")
    parent = Parent.objects.create(
        family=family,
        first_name=mark,
        last_name=mark,
        phone=f"070-{mark}",
        email=f"{mark}@example.com",
        relationship_type="Mother",
        allergies=mark,
        notes=mark,
        health_consent_status="granted",
        health_consent_at=timezone.now(),
        health_consent_notice_version="v1",
    )
    child = Child.objects.create(
        family=family,
        first_name=mark,
        last_name=mark,
        birthdate=date(2015, 1, 1),
        allergies=mark,
        notes=mark,
        health_consent_status="granted",
        health_consent_by=parent,
    )
    registration = Registration.objects.create(
        event=event,
        family=family,
        contact_email=f"{mark}@example.com",
        verification_token_hash=f"hash-{mark}"[:64],
        status=Registration.Status.CONFIRMED,
    )
    payment = Payment.objects.create(registration=registration, amount=Decimal("300"))
    PaymentEvent.objects.create(
        payment=payment, kind="received", amount=Decimal("300"), note="Swish 12 May"
    )
    extra = Extra.objects.create(event=event, name="T-shirt", price=50)
    RegistrationExtra.objects.create(
        registration=registration, extra=extra, attendee=child, price_at_registration=50
    )
    ticket = EventTicket.objects.create(
        attendee=child,
        event=event,
        registration=registration,
        external_ticket_code=f"{mark}-T1",
    )
    SessionTicket.objects.create(
        attendee=parent, session=session, external_ticket_code=f"{mark}-T2"
    )
    record = CheckInRecord.objects.create(
        attendee=child,
        session=session,
        check_in_staff=staff,
        check_out_time=timezone.now(),
        picked_up_by=mark,
    )

    def audit(user, entity_type, entity_id, **details):
        AuditLog.objects.create(
            user=user,
            action="x",
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details,
            source_ip=IP,
            session_id=mark,
        )

    audit(None, "CheckInRecord", record.id, child_id=str(child.id), child_name=mark)
    audit(
        None,
        "CheckInRecord",
        record.id,
        child_id=str(parent.id),
        child_name=mark,
        picked_up_by=mark,
    )
    audit(
        None,
        "SessionTicket",
        "gone",
        attendee_id=str(child.id),
        attendee_name=mark,
        granted_by="volunteer",
    )
    audit(None, "EventTicket", ticket.id, attendee=mark)
    audit(None, "Registration", registration.id, reference_code="x")
    audit(None, "Payment", payment.id, kind="received")
    audit(None, "Parent", parent.id, qr_code="ABC")
    return family


def everything_about(family) -> str:
    rows = [family, *Parent.objects.filter(family=family)]
    rows += Child.objects.filter(family=family)
    rows += family.attendees.all()
    rows += family.registrations.all()
    rows += EventTicket.objects.filter(attendee__family=family)
    rows += SessionTicket.objects.filter(attendee__family=family)
    rows += CheckInRecord.objects.filter(attendee__family=family)
    rows += AuditLog.objects.all()
    # The token hash is not personal data and stays; it carries the marker
    # only to be unique.
    return core_serializers.serialize("json", rows).replace(f"hash-{MARK}", "")


class ScrubTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="s", password="pw")

    def test_no_marker_survives(self):
        family = make_full_family(self.staff)
        self.assertIn(MARK, everything_about(family))
        scrub_family(family)
        scrub_family_audit_logs(family)
        family.refresh_from_db()
        left = everything_about(family)
        self.assertNotIn(MARK, left)
        self.assertNotIn(IP, left)
        self.assertIsNotNone(family.parents.first().anonymized_at)

    def test_ledger_notes_and_consent_evidence_are_kept(self):
        family = make_full_family(self.staff)
        code = family.registrations.get().reference_code
        scrub_family(family)
        registration = family.registrations.get()
        self.assertEqual(registration.reference_code, code)
        self.assertEqual(registration.payment.amount, Decimal("300"))
        self.assertEqual(registration.payment.events.get().note, "Swish 12 May")
        parent = family.parents.first()
        self.assertEqual(parent.health_consent_status, "granted")
        self.assertEqual(parent.health_consent_notice_version, "v1")
        self.assertIsNotNone(parent.health_consent_at)
        self.assertEqual(family.children.first().health_consent_by, parent)

    def test_other_families_and_staff_rows_are_untouched(self):
        make_full_family(self.staff, "Other")
        family = make_full_family(self.staff)
        mine = AuditLog.objects.create(
            user=self.staff,
            action="record_viewed",
            entity_type="Family",
            entity_id=str(family.id),
            source_ip=IP,
        )
        scrub_family(family)
        scrub_family_audit_logs(family)
        mine.refresh_from_db()
        self.assertEqual(mine.source_ip, IP)
        self.assertEqual(
            AuditLog.objects.filter(details__child_name="Other").count(), 2
        )
        self.assertTrue(Registration.objects.filter(contact_email__startswith="Other"))

    def test_erasure_scrubs_audit_rows_of_parents_and_tickets(self):
        grant(self.staff, COORDINATOR)
        client = APIClient()
        client.force_authenticate(user=self.staff)
        family = make_full_family(self.staff)
        response = client.post(f"/api/families/{family.id}/erase/")
        self.assertEqual(response.status_code, 200)
        left = core_serializers.serialize("json", AuditLog.objects.all())
        self.assertNotIn(MARK, left)

    def test_payment_status_does_not_answer_for_the_placeholder_address(self):
        cache.clear()
        family = make_full_family(self.staff)
        scrub_family(family)
        registration = family.registrations.get()
        response = APIClient().post(
            "/api/registrations/payment-status/",
            {
                "reference_code": registration.reference_code,
                "contact_email": registration.contact_email,
            },
        )
        self.assertEqual(response.status_code, 404)


class ExportTests(TestCase):
    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="s", password="pw")

    def test_json_covers_registrations_tickets_payments_and_audit(self):
        family = make_full_family(self.staff)
        export = json.loads(json.dumps(build_family_export(family), default=str))
        for person in (export["parents"][0], export["children"][0]):
            self.assertEqual((person["allergies"], person["notes"]), (MARK, MARK))
        registration = export["registrations"][0]
        self.assertEqual(registration["contact_email"], f"{MARK}@example.com")
        self.assertEqual(registration["extras"][0]["name"], "T-shirt")
        self.assertEqual(registration["payment"]["events"][0]["note"], "Swish 12 May")
        self.assertEqual(
            {t["external_ticket_code"] for t in export["tickets"]},
            {f"{MARK}-T1", f"{MARK}-T2"},
        )
        self.assertEqual(
            {log["entity_type"] for log in export["audit_logs"]},
            {
                "CheckInRecord",
                "SessionTicket",
                "EventTicket",
                "Registration",
                "Payment",
                "Parent",
            },
        )
        self.assertNotIn("volunteer", json.dumps(export))

    def test_csv_has_parent_health_text_consent_and_registrations(self):
        family = make_full_family(self.staff)
        text = family_export_to_csv(build_family_export(family))
        parent_row = next(r for r in text.splitlines() if "Mother" in r)
        self.assertIn(f",{MARK},{MARK},granted,", parent_row)
        for expected in ("registration_contact_email", "Swish 12 May", "T-shirt"):
            self.assertIn(expected, text)


@override_settings(IMPORT_RUN_RETENTION_DAYS=100)
class ImportRunRetentionTests(TestCase):
    def _run(self, **dates):
        source = ImportSource.objects.create(name="FP")
        return ImportRun.objects.create(
            source=source,
            raw_data={"b1": {"name": MARK}},
            log=[{"booking_key": "b1", "action": "child_created", "details": MARK}],
            summary={"children_created": 1, "warnings": [MARK, MARK], "errors": []},
            **dates,
        )

    def test_old_runs_lose_names_and_keep_counts(self):
        old = self._run(finished_at=timezone.now() - timedelta(days=101))
        call_command("anonymize_expired_data", "--dry-run", stdout=StringIO())
        old.refresh_from_db()
        self.assertIsNotNone(old.raw_data)

        call_command("anonymize_expired_data", stdout=StringIO())
        old.refresh_from_db()
        self.assertIsNone(old.raw_data)
        self.assertNotIn(MARK, json.dumps([old.log, old.summary]))
        self.assertEqual(old.log[0]["action"], "child_created")
        self.assertEqual(old.summary["children_created"], 1)

        call_command("anonymize_expired_data", stdout=StringIO())
        counts = [
            entry.details["import_runs_stripped"]
            for entry in AuditLog.objects.order_by("timestamp")
        ]
        self.assertEqual(counts, [1, 0])

    def test_recent_and_undated_runs_are_kept(self):
        recent = self._run(finished_at=timezone.now() - timedelta(days=99))
        undated = self._run()
        call_command("anonymize_expired_data", stdout=StringIO())
        for run in (recent, undated):
            run.refresh_from_db()
            self.assertIsNotNone(run.raw_data)


class RescrubCommandTests(TestCase):
    """Families anonymised by the version that left data behind."""

    WHEN = timezone.now() - timedelta(days=30)

    def setUp(self):
        self.staff = get_user_model().objects.create_user(username="s", password="pw")

    def _old_style(self, mark=MARK, *, event=None):
        family = make_full_family(self.staff, mark, event=event)
        family.attendees.update(first_name="REDACTED", last_name="REDACTED")
        Parent.objects.filter(family=family).update(phone=None, email=None)
        Child.objects.filter(family=family).update(
            allergies=None, notes=None, birthdate=None, anonymized_at=self.WHEN
        )
        CheckInRecord.objects.filter(attendee__family=family).update(
            check_in_time=self.WHEN - timedelta(days=1), picked_up_by="REDACTED"
        )
        family.registrations.update(submitted_at=self.WHEN - timedelta(days=1))
        Family.objects.filter(pk=family.pk).update(
            last_name="REDACTED", external_booking_id=None, anonymized_at=self.WHEN
        )
        family.refresh_from_db()
        return family

    def _run(self, *args):
        out = StringIO()
        call_command("rescrub_anonymized_families", *args, stdout=out)
        return out.getvalue()

    def test_reports_only_by_default(self):
        family = self._old_style()
        before = everything_about(family)
        out = self._run()
        self.assertIn("1 families to scrub", out)
        self.assertIn("registration contact address", out)
        self.assertEqual(everything_about(family), before)

    def test_apply_scrubs_once_and_keeps_the_original_date(self):
        family = self._old_style()
        self._run("--apply")
        family.refresh_from_db()
        self.assertNotIn(MARK, everything_about(family))
        self.assertEqual(family.anonymized_at, self.WHEN)
        self.assertIn("0 families scrubbed", self._run("--apply"))

    def test_skips_families_in_use(self):
        today = timezone.localdate()
        upcoming = Event.objects.create(
            name="Next", start_date=today, end_date=today + timedelta(days=5)
        )
        with_ticket = self._old_style("Ticket", event=upcoming)
        with_ticket.registrations.update(status="cancelled")
        with_registration = self._old_style("Regis")
        Registration.objects.filter(family=with_registration).update(event=upcoming)
        checked_in = self._old_style("Door")
        CheckInRecord.objects.filter(attendee__family=checked_in).update(
            check_out_time=None
        )
        new_member = self._old_style("Newborn")
        Child.objects.create(family=new_member, first_name="Ida", last_name="Ny")

        out = self._run("--apply")
        self.assertIn(f"skip {with_ticket.id}: upcoming_ticket", out)
        self.assertIn(f"skip {with_registration.id}: live_registration", out)
        self.assertIn(f"skip {checked_in.id}: open_checkin", out)
        self.assertIn(f"skip {new_member.id}: used_since_anonymisation", out)
        self.assertEqual(new_member.children.filter(first_name="Ida").count(), 1)

    def test_families_not_anonymised_are_never_touched(self):
        family = make_full_family(self.staff)
        self._run("--apply")
        family.refresh_from_db()
        self.assertEqual(family.last_name, MARK)
        self.assertIsNone(family.anonymized_at)
