"""Which families the daily retention run may anonymise. Being too eager cannot
be undone, so most cases here are families that must be left alone."""

from datetime import timedelta
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.utils import timezone

from checkins.models import AuditLog, CheckInRecord
from events.models import Event, EventTicket, Session, SessionTicket
from families.models import Child, Family
from registrations.models import Registration

DAYS = 365
S = Registration.Status


@override_settings(DATA_RETENTION_DAYS=DAYS)
class RetentionRuleTests(TestCase):
    def setUp(self):
        self.now = timezone.now()

    def _family(self, *, checked_in_days=None, created_days=1000):
        family = Family.objects.create(
            last_name="Berg",
            created_at=self.now - timedelta(days=created_days),
            last_participation_date=None
            if checked_in_days is None
            else self.now - timedelta(days=checked_in_days),
        )
        child = Child.objects.create(family=family, first_name="Kim", last_name="B")
        return family, child

    def _event(self, ended_days, *, session_end_days=None):
        end = timezone.localdate() - timedelta(days=ended_days)
        event = Event.objects.create(
            name="Camp", start_date=end - timedelta(days=1), end_date=end
        )
        if session_end_days is not None:
            session_end = self.now - timedelta(days=session_end_days)
            Session.objects.create(
                name="Late",
                event=event,
                start_time=session_end - timedelta(hours=1),
                end_time=session_end,
            )
        return event

    def _register(self, family, event, status=S.CONFIRMED, *, submitted_days=900):
        registration = Registration.objects.create(
            event=event,
            family=family,
            contact_email="a@example.com",
            verification_token_hash=str(family.id),
            status=status,
        )
        Registration.objects.filter(pk=registration.pk).update(
            submitted_at=self.now - timedelta(days=submitted_days)
        )
        return registration

    def _run(self, *args):
        out = StringIO()
        call_command("anonymize_expired_data", *args, stdout=out)
        return out.getvalue()

    def assertKept(self, family, reason):
        self.assertIn(f"Kept, {reason}: 1", self._run("--dry-run"))
        self._run()
        family.refresh_from_db()
        self.assertIsNone(family.anonymized_at)
        self.assertEqual(family.last_name, "Berg")

    def assertAnonymised(self, family):
        self._run()
        family.refresh_from_db()
        self.assertIsNotNone(family.anonymized_at)

    # Never checked in

    def test_old_family_that_never_checked_in_is_anonymised(self):
        family, _child = self._family()
        self.assertIn("1 never checked in", self._run("--dry-run"))
        self.assertAnonymised(family)

    def test_recently_created_family_is_kept(self):
        family, _child = self._family(created_days=DAYS - 1)
        self.assertKept(family, "recent_activity")

    def test_recently_created_family_with_an_ancient_event_is_kept(self):
        family, child = self._family(created_days=10)
        EventTicket.objects.create(attendee=child, event=self._event(2000))
        self.assertKept(family, "recent_activity")

    # Upcoming events, however old the family is

    def test_ticket_for_an_upcoming_event_is_kept(self):
        for checked_in_days in (None, 900):
            with self.subTest(checked_in_days=checked_in_days):
                Family.objects.all().delete()
                family, child = self._family(checked_in_days=checked_in_days)
                EventTicket.objects.create(attendee=child, event=self._event(-30))
                self.assertKept(family, "upcoming_ticket")

    def test_event_that_ends_today_has_not_ended(self):
        family, child = self._family()
        EventTicket.objects.create(attendee=child, event=self._event(0))
        self.assertKept(family, "upcoming_ticket")

    def test_session_past_the_events_end_date_counts(self):
        family, child = self._family()
        event = self._event(900, session_end_days=-5)
        SessionTicket.objects.create(attendee=child, session=event.sessions.get())
        self.assertKept(family, "upcoming_ticket")

    def test_live_registration_without_tickets_is_kept(self):
        for status in (
            S.PENDING_VERIFICATION,
            S.PENDING_PAYMENT,
            S.PENDING_REVIEW,
            S.CONFIRMED,
        ):
            with self.subTest(status=status):
                Family.objects.all().delete()
                family, _child = self._family()
                self._register(family, self._event(-30), status)
                self.assertKept(family, "live_registration")

    def test_open_check_in_is_kept(self):
        family, child = self._family(checked_in_days=900)
        event = self._event(900, session_end_days=900)
        CheckInRecord.objects.create(
            attendee=child,
            session=event.sessions.get(),
            check_in_staff=get_user_model().objects.create_user(username="s"),
        )
        self.assertKept(family, "open_checkin")

    # The clock

    def test_clock_starts_at_the_end_of_the_event(self):
        family, _child = self._family()
        self._register(family, self._event(DAYS - 2))
        self.assertKept(family, "recent_activity")

        Family.objects.all().delete()
        family, _child = self._family()
        self._register(family, self._event(DAYS + 2))
        self.assertAnonymised(family)

    def test_recent_submission_or_child_edit_is_activity(self):
        family, _child = self._family()
        self._register(family, self._event(900), submitted_days=10)
        self.assertKept(family, "recent_activity")

        Family.objects.all().delete()
        family, child = self._family(checked_in_days=900)
        Child.objects.filter(pk=child.pk).update(last_participation_date=self.now)
        self.assertKept(family, "recent_activity")

    def test_pending_review_ages_out_after_the_event(self):
        family, _child = self._family()
        self._register(family, self._event(DAYS + 2), S.PENDING_REVIEW)
        self.assertAnonymised(family)

    def test_cancelled_registration_for_an_upcoming_event_still_counts_as_recent(self):
        family, _child = self._family()
        self._register(family, self._event(-30), S.CANCELLED)
        self.assertKept(family, "recent_activity")

    def test_one_failing_family_does_not_stop_the_rest(self):
        from unittest.mock import patch

        from families import dsar

        bad, _child = self._family()
        good, _child = self._family()

        def scrub(family, **kwargs):
            if family.pk == bad.pk:
                raise RuntimeError("boom")
            dsar.scrub_family(family, **kwargs)

        command = "families.management.commands.anonymize_expired_data"
        with (
            patch(f"{command}.scrub_family", side_effect=scrub),
            self.assertLogs(command, level="ERROR"),
        ):
            self._run()
        bad.refresh_from_db()
        good.refresh_from_db()
        self.assertIsNone(bad.anonymized_at)
        self.assertIsNotNone(good.anonymized_at)
        entry = AuditLog.objects.get(action="anonymize_retention")
        self.assertEqual(entry.details["families_failed"], 1)
