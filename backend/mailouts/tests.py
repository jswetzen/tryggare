"""Mailouts: who the filter picks, that nobody is mailed twice or by mistake."""

import hmac
import json
import smtplib
import time
from datetime import date, timedelta
from decimal import Decimal
from importlib import import_module
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.core.mail import get_connection
from django.core.mail.backends.locmem import EmailBackend as LocmemBackend
from django.test import Client, TestCase, override_settings
from django.utils import timezone, translation
from rest_framework.test import APIClient

from accounts.models import AdminUser
from accounts.roles import COORDINATOR, ROLE_PERMISSIONS, VOLUNTEER, grant
from checkins.models import AuditLog, CheckInRecord
from events.models import (
    Event,
    EventTicket,
    Extra,
    ExtraChoice,
    Session,
    SessionTicket,
    TicketType,
)
from families.dsar import build_family_export, family_export_to_csv, scrub_family
from families.models import Child, Family, Parent
from notifications.models import EmailSendLog, MailProvider
from notifications.providers import can_send_in_bulk
from notifications.testing import mail_provider, with_mail
from registrations.models import (
    Payment,
    PaymentEvent,
    Registration,
    RegistrationExtra,
)

from . import audience, optout, sending
from .models import Mailout, MailoutRecipient, OptOut, SavedFilter
from .sending import run_mailouts
from .text import fill_in
from .views import TestMailThrottle

S = Registration.Status
R = MailoutRecipient.Status

BULK = with_mail(allows_bulk=True)
SEND = "django.core.mail.backends.locmem.EmailBackend.send_messages"
OPEN = "django.core.mail.backends.locmem.EmailBackend.open"


class MailoutTestCase(TestCase):
    def setUp(self):
        today = timezone.localdate()
        self.event = Event.objects.create(
            name="Lägret", start_date=today, end_date=today + timedelta(days=2)
        )
        self.staff = AdminUser.objects.create_user(username="koord", name="Kim")
        grant(self.staff, COORDINATOR)
        self.api = APIClient()
        self.api.force_authenticate(self.staff)

    def session(self, name):
        now = timezone.now()
        return Session.objects.create(
            event=self.event, name=name, start_time=now, end_time=now
        )

    def family(self, name, parent_email=None):
        family = Family.objects.create(last_name=name)
        Parent.objects.create(
            family=family,
            first_name=f"{name}förälder",
            last_name=name,
            email=parent_email,
        )
        child = Child.objects.create(family=family, first_name="Barn", last_name=name)
        return family, child

    def registered(self, name, email=None, status=S.CONFIRMED, amount=None, **ticket):
        family, child = self.family(name)
        registration = Registration.objects.create(
            event=self.event,
            family=family,
            contact_email=email or f"{name.lower()}@example.com",
            verification_token_hash=name,
            status=status,
        )
        if amount is not None:
            Payment.objects.create(registration=registration, amount=Decimal(amount))
        EventTicket.objects.create(
            event=self.event, attendee=child, registration=registration, **ticket
        )
        return registration

    def emails(self, **criteria):
        found = audience.audience(self.event, criteria)
        return {r.email for r in found.reachable}

    def draft(self, **fields):
        fields.setdefault("subject", "Snart dags för {event}")
        fields.setdefault("body", "Hej {name}!\nVi ses {dates}.")
        return Mailout.objects.create(event=self.event, **fields)

    def post(self, mailout, action, data=None):
        return self.api.post(
            f"/api/mailouts/{mailout.pk}/{action}/", data, format="json"
        )

    def send(self, mailout):
        token = self.post(mailout, "preview").data["token"]
        return self.post(mailout, "send", {"token": token})


class AudienceTests(MailoutTestCase):
    def test_status_default_and_choices(self):
        for status in S:
            self.registered(status.value, status=status)
        everyone = {
            "confirmed@example.com",
            "pending_payment@example.com",
            "pending_review@example.com",
        }
        self.assertEqual(self.emails(), everyone)
        self.assertEqual(self.emails(status=["cancelled"]), {"cancelled@example.com"})
        self.assertEqual(
            self.emails(status=["confirmed", "pending_payment"]),
            {"confirmed@example.com", "pending_payment@example.com"},
        )

    def test_payment(self):
        self.registered("Gratis")
        self.registered("Obetald", amount="200")
        for name, paid in (("Delvis", "50"), ("Betald", "200")):
            registration = self.registered(name, amount="200")
            PaymentEvent.objects.create(
                payment=registration.payment,
                kind=PaymentEvent.Kind.RECEIVED,
                amount=Decimal(paid),
            )
        self.assertEqual(
            self.emails(payment=["unpaid"]),
            {"obetald@example.com", "delvis@example.com"},
        )
        self.assertEqual(self.emails(payment=["paid"]), {"betald@example.com"})
        self.assertEqual(self.emails(payment=["free"]), {"gratis@example.com"})

    def test_session_includes_passes_and_fields_combine_with_and(self):
        sat, sun = self.session("Lördag"), self.session("Söndag")
        kind = TicketType.objects.create(event=self.event, name="Dag", price=0)
        self.registered("Pass")
        registration = self.registered("Dag")
        EventTicket.objects.filter(registration=registration).delete()
        SessionTicket.objects.create(
            session=sat,
            attendee=registration.family.children.get(),
            registration=registration,
            ticket_type=kind,
        )
        sat, sun, kind = str(sat.pk), str(sun.pk), str(kind.pk)
        self.assertEqual(self.emails(session=[sun]), {"pass@example.com"})
        self.assertEqual(
            self.emails(session=[sat, sun]), {"pass@example.com", "dag@example.com"}
        )
        self.assertEqual(
            self.emails(session=[sat], ticket_type=[kind]), {"dag@example.com"}
        )
        self.assertEqual(self.emails(session=[sun], ticket_type=[kind]), set())

    def test_extras_for_a_person_or_the_whole_registration(self):
        extra = Extra.objects.create(event=self.event, name="Middag")
        for name in ("Alla", "En"):
            registration = self.registered(name)
            RegistrationExtra.objects.create(
                registration=registration,
                extra=extra,
                attendee=registration.family.children.get().attendee_ptr
                if name == "En"
                else None,
                price_at_registration=0,
            )
        self.registered("Ingen")
        self.assertEqual(
            self.emails(extra=[str(extra.pk)]), {"alla@example.com", "en@example.com"}
        )

    def test_attendance_looks_at_the_chosen_sessions(self):
        sat, sun = self.session("Lördag"), self.session("Söndag")
        came = self.registered("Kom")
        self.registered("Uteblev")
        CheckInRecord.objects.create(
            attendee=came.family.children.get(), session=sat, check_in_staff=self.staff
        )
        self.assertEqual(self.emails(attendance=["in"]), {"kom@example.com"})
        self.assertEqual(self.emails(attendance=["out"]), {"uteblev@example.com"})
        self.assertEqual(self.emails(attendance=["in"], session=[str(sun.pk)]), set())

    def test_other_events_are_out_of_reach(self):
        self.registered("Här")
        Registration.objects.update(
            event=Event.objects.create(
                name="Annat",
                start_date=self.event.start_date,
                end_date=self.event.end_date,
            )
        )
        EventTicket.objects.update(event=Event.objects.get(name="Annat"))
        self.assertEqual(self.emails(), set())

    def test_family_without_a_registration(self):
        for name, email in (("Import", "import@example.com"), ("Utan", None)):
            _family, child = self.family(name, email)
            EventTicket.objects.create(event=self.event, attendee=child)
        found = audience.audience(self.event, {"status": ["none"]})
        self.assertEqual([r.email for r in found.reachable], ["import@example.com"])
        self.assertEqual([r.name for r in found.unreachable], ["Utanförälder"])
        self.assertEqual(found.people, 2)

    def test_one_mail_per_address(self):
        self.registered("Ett", "Samma@example.com")
        self.registered("Två", "samma@example.com")
        found = audience.audience(self.event, {})
        self.assertEqual((len(found.reachable), found.people), (1, 2))

    def test_extra_ticket_from_staff_does_not_add_the_other_parent(self):
        registration = self.registered("Berg")
        sibling = Child.objects.create(
            family=registration.family, first_name="Syskon", last_name="Berg"
        )
        Parent.objects.create(
            family=registration.family,
            first_name="A",
            last_name="Berg",
            email="other@example.com",
        )
        EventTicket.objects.create(event=self.event, attendee=sibling)
        self.assertEqual(self.emails(), {"berg@example.com"})
        self.assertEqual(self.emails(status=["none"]), {"berg@example.com"})

    def test_anonymised_family_is_left_out(self):
        scrub_family(self.registered("Berg").family)
        self.assertEqual(audience.audience(self.event, {}).people, 0)

    def test_a_deleted_choice_breaks_the_filter_instead_of_widening_it(self):
        self.registered("Berg")
        session = self.session("Lördag")
        gone = [str(session.pk)]
        saved = SavedFilter.objects.create(
            event=self.event, name="Lördag", criteria={"session": gone}
        )
        mailout = self.draft(criteria={"session": gone})
        session.delete()
        response = self.api.get(f"/api/mailout-filters/{saved.pk}/")
        self.assertIsNone(response.data["sentence"])
        self.assertEqual(self.post(mailout, "preview").status_code, 400)
        mail_provider(allows_bulk=True)
        with self.settings(DEMO_MODE=False):
            response = self.post(mailout, "send", {"token": "x"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(mailout.recipients.count(), 0)
        for bad in (
            {"session": []},
            {"session": "x"},
            {"nope": ["x"]},
            ["x"],
            {"status": [["x"]]},
        ):
            with self.subTest(bad=bad), self.assertRaises(audience.BrokenFilter):
                audience.audience(self.event, bad)

    def test_health_hints_are_not_offered(self):
        extra = Extra.objects.create(event=self.event, name="Lunch")
        ExtraChoice.objects.create(extra=extra, label="Glutenfri")
        for value in ("Glutenfri", "allerg"):
            self.assertNotIn(value, str(audience.describe_fields(self.event)))

    def test_sentence(self):
        criteria = {"payment": ["unpaid"], "status": ["confirmed", "pending_payment"]}
        with translation.override("en"):
            self.assertEqual(
                audience.sentence(self.event, criteria),
                "Everyone at Lägret who has a confirmed registration or has a "
                "registration waiting for payment, and who has not paid in full",
            )
            self.assertEqual(audience.sentence(self.event, {}), "Everyone at Lägret")
        with translation.override("sv"):
            self.assertEqual(
                audience.sentence(self.event, criteria),
                "Alla på Lägret som har en bekräftad anmälan eller har en anmälan "
                "som väntar på betalning, och som inte har betalat hela avgiften",
            )


@BULK
class SendingTests(MailoutTestCase):
    def test_from_draft_to_result(self):
        self.registered("Berg")
        _family, child = self.family("Utan")
        EventTicket.objects.create(event=self.event, attendee=child)
        mailout = self.draft()
        preview = self.post(mailout, "preview").data
        self.assertEqual((preview["addresses"], preview["people"]), (1, 2))
        self.assertEqual(preview["example"]["subject"], "Snart dags för Lägret")
        response = self.post(mailout, "send", {"token": preview["token"]})
        self.assertEqual(response.status_code, 202)
        self.assertEqual(mail.outbox, [])  # In the background, not the request.
        run_mailouts()
        run_mailouts()
        (sent,) = mail.outbox
        self.assertEqual(
            (sent.to, sent.from_email), (["berg@example.com"], "info@example.com")
        )
        # All but the link, which the preview does not give away.
        shown, _sep, _link = preview["example"]["body"].rpartition("/")
        self.assertEqual(sent.body.rpartition("/")[0], shown)
        self.assertIn("Hej Bergförälder!", sent.body)
        data = self.api.get(f"/api/mailouts/{mailout.pk}/").data
        self.assertEqual(data["status"], "sent")
        self.assertEqual(data["results"], {"sent": 1, "no_address": 1})
        rows = self.api.get(f"/api/mailouts/{mailout.pk}/recipients/").data
        self.assertEqual(
            {r["name"]: r["status"] for r in rows},
            {"Bergförälder": "sent", "Utanförälder": "no_address"},
        )
        self.assertTrue(AuditLog.objects.filter(action="mailout_sent").exists())

    def test_dates_do_not_repeat_themselves(self):
        for start, end, expected in (
            (date(2027, 2, 22), date(2027, 2, 22), "22 februari 2027"),
            (date(2027, 2, 22), date(2027, 2, 24), "22\u201324 februari 2027"),
            (date(2027, 2, 27), date(2027, 3, 1), "27 februari \u2013 1 mars 2027"),
            (
                date(2027, 12, 30),
                date(2028, 1, 2),
                "30 december 2027 \u2013 2 januari 2028",
            ),
        ):
            event = Event(name="X", start_date=start, end_date=end)
            self.assertEqual(
                fill_in("{dates}", event, name="", language="sv"), expected
            )

    def test_cannot_be_sent_twice_or_changed_after(self):
        self.registered("Berg")
        mailout = self.draft()
        self.send(mailout)
        self.assertEqual(self.send(mailout).data["code"], "not_a_draft")
        url = f"/api/mailouts/{mailout.pk}/"
        self.assertEqual(self.api.patch(url, {"body": "Nytt"}).status_code, 400)
        self.assertEqual(self.api.delete(url).status_code, 400)

    def test_audience_changed_since_the_preview(self):
        self.registered("Berg")
        mailout = self.draft()
        token = self.post(mailout, "preview").data["token"]
        self.registered("Ny")
        response = self.post(mailout, "send", {"token": token})
        self.assertEqual(
            (response.status_code, response.data["code"]), (409, "audience_changed")
        )
        self.assertEqual(mailout.recipients.count(), 0)

    def test_empty_text_or_nobody(self):
        self.assertEqual(self.send(self.draft()).data["code"], "nobody")
        self.registered("Berg")
        self.assertEqual(self.send(self.draft(body=" ")).data["code"], "incomplete")

    def test_an_interrupted_run_does_not_mail_anyone_twice(self):
        for name in ("A", "B", "C"):
            self.registered(name)
        mailout = self.draft()
        self.send(mailout)
        first = mailout.recipients.first()
        # The process died after handing this one over, before noting it.
        MailoutRecipient.objects.filter(pk=first.pk).update(
            status=R.SENDING, attempted_at=timezone.now()
        )
        run_mailouts()
        mailout.refresh_from_db()
        self.assertEqual((len(mail.outbox), mailout.status), (2, "sending"))
        MailoutRecipient.objects.filter(pk=first.pk).update(
            attempted_at=timezone.now() - timedelta(minutes=11)
        )
        run_mailouts()
        mailout.refresh_from_db()
        first.refresh_from_db()
        self.assertEqual((len(mail.outbox), mailout.status), (2, "sent"))
        self.assertEqual((first.status, first.reason), ("failed", "unknown"))

    def outcomes(self, *effects):
        for name in "ABC"[: len(effects)]:
            self.registered(name)
        mailout = self.draft()
        self.send(mailout)
        with patch(SEND, side_effect=effects):
            run_mailouts()
        return mailout, [r.status for r in mailout.recipients.order_by("email")]

    def test_a_refused_address_does_not_stop_the_rest(self):
        refused = smtplib.SMTPRecipientsRefused({"a@example.com": (550, b"no")})
        mailout, statuses = self.outcomes(refused, 1, 1)
        self.assertCountEqual(statuses, ["failed", "sent", "sent"])
        mailout.refresh_from_db()
        self.assertEqual(mailout.status, "sent")

    def test_a_lost_connection_is_never_retried(self):
        mailout, statuses = self.outcomes(smtplib.SMTPServerDisconnected("x"), 1)
        self.assertCountEqual(statuses, ["failed", "sent"])
        run_mailouts()
        self.assertEqual(mail.outbox, [])

    def test_a_closing_server_holds_everyone_back(self):
        _mailout, statuses = self.outcomes(smtplib.SMTPDataError(421, b"closing"), 1)
        self.assertEqual(statuses, ["pending", "pending"])
        run_mailouts()
        self.assertEqual(len(mail.outbox), 2)

    def test_server_down_waits_and_then_gives_up(self):
        self.registered("Berg")
        mailout = self.draft()
        self.send(mailout)
        with patch(OPEN, side_effect=OSError("down")):
            run_mailouts()
            self.assertEqual(mailout.recipients.get().status, "pending")
        Mailout.objects.update(queued_at=timezone.now() - timedelta(hours=25))
        run_mailouts()
        self.assertEqual(mail.outbox, [])
        self.assertEqual(mailout.recipients.get().reason, "expired")
        mailout.refresh_from_db()
        self.assertEqual(mailout.status, "sent")

    @override_settings(MAILOUT_SEND_LIMIT_MAX=1, EMAIL_SEND_BUDGET_MAX=1)
    def test_own_limit_leaves_registration_mail_alone(self):
        self.registered("A")
        self.registered("B")
        self.send(self.draft())
        run_mailouts()
        run_mailouts()
        self.assertEqual(len(mail.outbox), 1)
        with override_settings(EMAIL_SEND_BUDGET_MAX=4):
            self.assertTrue(can_send_in_bulk())
        EmailSendLog.objects.update(sent_at=timezone.now() - timedelta(hours=5))
        run_mailouts()
        self.assertEqual(len(mail.outbox), 2)

    def test_stop(self):
        self.registered("Berg")
        mailout = self.draft()
        self.send(mailout)
        self.assertEqual(self.post(mailout, "stop").data["status"], "stopped")
        run_mailouts()
        self.assertEqual(mail.outbox, [])

    def test_erased_while_waiting(self):
        registration = self.registered("Berg")
        self.registered("Kvar")
        self.send(self.draft())
        registration.family.delete()
        run_mailouts()
        self.assertEqual([m.to for m in mail.outbox], [["kvar@example.com"]])

    def test_the_whole_mail_is_in_the_language_it_was_written_in(self):
        self.registered("Berg").__class__.objects.update(locale="en")
        fields = {"event": str(self.event.pk), "subject": "Hej", "body": "{dates}"}
        for language, expected in (("sv", "Du får det här"), ("en", "You get this")):
            created = self.api.post(
                "/api/mailouts/",
                fields,
                format="json",
                headers={"Accept-Language": language},
            )
            self.send(Mailout.objects.get(pk=created.data["id"]))
            run_mailouts()
            self.assertIn(expected, mail.outbox[-1].body)

    def test_test_mail(self):
        response = self.post(self.draft(), "test", {"to": "me@example.com"})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Hej Kim!", mail.outbox[0].body)

    def test_the_mailouts_own_provider(self):
        self.registered("Berg")
        self.mail_provider.for_mailouts = False
        self.mail_provider.save()
        for fields, server, route in (
            ({"kind": "lettermint"}, "smtp.lettermint.co", "broadcast"),
            ({"host": "smtp.other.example"}, "smtp.other.example", None),
        ):
            mail.outbox.clear()
            mail_provider(
                sender="ut@example.com",
                allows_bulk=True,
                for_registrations=False,
                **fields,
            )
            with (
                self.subTest(server),
                patch(
                    "notifications.models.get_connection", wraps=get_connection
                ) as opened,
            ):
                mailout = self.draft()
                self.send(mailout)
                run_mailouts()
                self.assertEqual(opened.call_args.kwargs["host"], server)
                sent = mail.outbox[0]
                self.assertEqual(sent.from_email, "ut@example.com")
                self.assertEqual(sent.extra_headers.get("X-Lettermint-Route"), route)
                self.assertEqual(
                    sent.extra_headers.get("X-LM-Metadata-recipient"),
                    route and str(mailout.recipients.get().pk),
                )

    def test_bulk_is_refused_unless_allowed_and_always_through_simply(self):
        self.registered("Berg")
        mailout = self.draft()
        rows = MailProvider.objects.filter(pk=self.mail_provider.pk)
        for change, code in (
            ({"allows_bulk": False}, "bulk_not_allowed"),
            ({"host": "smtp.simply.com"}, "bulk_not_allowed"),
            ({"host": "SMTP.Simply.com."}, "bulk_not_allowed"),
            ({"for_mailouts": False}, "not_configured"),
        ):
            with self.subTest(change):
                rows.update(**change)
                self.assertEqual(self.post(mailout, "preview").data["blocked"], code)
                self.assertEqual(self.send(mailout).data["code"], code)
                self.assertEqual(
                    self.post(mailout, "test", {"to": "a@b.se"}).data["code"], code
                )
                self.mail_provider.save()
        # Switched off after sending began: what waits stays unsent.
        self.send(mailout)
        rows.update(allows_bulk=False)
        run_mailouts()
        self.assertEqual(mail.outbox, [])


class ApiTests(MailoutTestCase):
    def test_text_is_checked(self):
        for field, value in (
            ("body", "Hej {nmae}"),
            ("subject", "Hej\nBcc: x@example.com"),
            ("criteria", {"session": ["gone"]}),
        ):
            with self.subTest(field):
                response = self.api.post(
                    "/api/mailouts/",
                    {"event": str(self.event.pk), field: value},
                    format="json",
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)

    def test_audience_endpoint(self):
        self.registered("Berg", amount="200")
        url = f"/api/mailouts/events/{self.event.pk}/audience/"
        described = self.api.get(url).data
        self.assertEqual([f["key"] for f in described["fields"]], list(audience.FIELDS))
        for preset in described["presets"]:
            response = self.api.post(
                url, {"criteria": preset["criteria"]}, format="json"
            )
            self.assertEqual(response.data["addresses"], 1, preset)
        row = response.data["reachable"][0]
        self.assertEqual(row["people"], ["Barn Berg"])
        self.assertEqual((row["name"], row["family"]), ("Bergförälder", "Berg"))

    def test_starting_points(self):
        """Ready-made, saved newest first, and last used ones that are neither."""
        self.registered("Berg", amount="200")
        self.registered("Dal")
        day = self.session("Lördag")
        SavedFilter.objects.create(
            event=self.event, name="Trasig", criteria={"session": ["borta"]}
        )
        SavedFilter.objects.create(
            event=self.event, name="Fria", criteria={"payment": ["free"]}
        )
        used = [
            {"status": ["confirmed"]},
            {"session": [str(day.pk)]},  # Older than the two last used.
            {"session": ["borta"]},
            {"payment": ["free"]},  # Saved.
            {"payment": ["unpaid"]},  # Ready-made.
            {"status": ["confirmed"]},  # Used before.
            {"payment": ["paid", "free"]},
        ]
        now = timezone.now()
        for age, criteria in enumerate([used[6], *used[2:6], used[0], used[1]]):
            self.draft(
                criteria=criteria,
                status=Mailout.Status.SENT,
                queued_at=now - timedelta(days=age),
            )
        self.draft(criteria={"attendance": ["in"]})  # Never sent.
        url = f"/api/mailouts/events/{self.event.pk}/audience/"
        data = self.api.get(url, headers={"accept-language": "sv"}).data
        self.assertEqual([p["people"] for p in data["presets"]], [2, 1])
        self.assertEqual(
            [(s["name"], s.get("people")) for s in data["saved"]],
            [("Fria", 1), ("Trasig", None)],
        )
        self.assertEqual(
            [(r["name"], r["people"]) for r in data["recent"]],
            [("Betalat hela eller Inget att betala", 1), ("Bekräftad", 2)],
        )

    def test_preview_of_a_chosen_recipient(self):
        self.registered("Berg")
        self.registered("Dal")
        mailout = self.draft()
        for to, shown in (
            ("dal@example.com", "dal@example.com"),
            ("borta@example.com", "berg@example.com"),
        ):
            example = self.post(mailout, "preview", {"to": to}).data["example"]
            self.assertEqual(example["to"], shown)
        self.assertIn("Bergförälder", example["body"])

    def test_saved_filter(self):
        body = {
            "event": str(self.event.pk),
            "name": "Obetalda",
            "criteria": {"payment": ["unpaid"]},
        }
        created = self.api.post("/api/mailout-filters/", body, format="json")
        self.assertEqual(created.status_code, 201)
        again = {**body, "name": "obetalda"}
        response = self.api.post("/api/mailout-filters/", again, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data)
        url = f"/api/mailout-filters/{created.data['id']}/"
        for change in ({"name": "Obetalda"}, {"criteria": {}}, {"name": "Alla"}):
            self.assertEqual(
                self.api.patch(url, change, format="json").status_code, 200
            )
        saved = SavedFilter.objects.get()
        self.assertEqual((saved.name, saved.criteria), ("Alla", {}))

    def test_the_grant_migration_matches_the_roles(self):
        migration = import_module("accounts.migrations.0007_grant_mailouts")
        granted = {f"{app}.{name}" for app, name in migration.MAILOUT_PERMISSIONS}
        in_role = {p for p in ROLE_PERMISSIONS[COORDINATOR] if "mailouts." in p}
        self.assertEqual(granted, in_role)

    def test_volunteers_get_nothing(self):
        volunteer = AdminUser.objects.create_user(username="vol")
        grant(volunteer, VOLUNTEER)
        self.api.force_authenticate(volunteer)
        mailout = self.draft()
        audience_url = f"/api/mailouts/events/{self.event.pk}/audience/"
        for method, url in (
            ("get", "/api/mailouts/"),
            ("post", "/api/mailouts/"),
            ("get", audience_url),
            ("post", audience_url),
            ("get", f"/api/mailouts/{mailout.pk}/recipients/"),
            ("post", f"/api/mailouts/{mailout.pk}/send/"),
            ("get", "/api/mailout-filters/"),
        ):
            with self.subTest(url):
                self.assertEqual(getattr(self.api, method)(url).status_code, 403)


@BULK
@override_settings(FRONTEND_BASE_URL="https://t.example")
class UnsubscribeTests(MailoutTestCase):
    def sent_link(self):
        """The link as it stands in the mail that was sent."""
        self.send(self.draft())
        run_mailouts()
        [link] = [
            line
            for line in mail.outbox[-1].body.splitlines()
            if line.startswith("https://t.example/unsubscribe/")
        ]
        return link

    def test_the_page_and_changing_ones_mind(self):
        self.registered("Berg", "Berg@example.com")
        token = self.sent_link().rsplit("/", 1)[1]
        url, visitor = f"/api/unsubscribe/{token}/", APIClient()
        self.assertEqual(visitor.get(url).data, {"opted_out": False})
        for opted_out, reached in ((True, set()), (False, {"Berg@example.com"})):
            visitor.post(url, {"opted_out": opted_out}, format="json")
            self.assertEqual(visitor.get(url).data, {"opted_out": opted_out})
            self.assertEqual(self.emails(), reached)

    def test_a_request_without_a_choice_changes_nothing(self):
        optout.opt_out("a@b.se")
        url = f"/api/unsubscribe/{optout.link('a@b.se').rsplit('/', 1)[1]}/"
        for kind, status in (("json", 400), ("multipart", 415)):
            self.assertEqual(self.api.post(url, {}, format=kind).status_code, status)
        self.assertTrue(OptOut.objects.exists())

    def test_one_click_from_the_mail_program(self):
        self.registered("Berg")
        link = self.sent_link()
        headers = mail.outbox[0].message()
        self.assertEqual(headers["List-Unsubscribe"], f"<{link}>")
        self.assertEqual(headers["List-Unsubscribe-Post"], "List-Unsubscribe=One-Click")
        # The mail program holds no cookie, and must not be asked for one.
        response = Client(enforce_csrf_checks=True).post(
            link.removeprefix("https://t.example"), {"List-Unsubscribe": "One-Click"}
        )
        self.assertEqual(response.status_code, 200)
        found = audience.audience(self.event, {})
        self.assertEqual((found.reachable, found.people), ([], 1))
        self.assertTrue(found.unreachable[0].opted_out)

    def test_forged_links_do_nothing(self):
        for token in ("x", "x.y", optout.link("a@b.se").rsplit("/", 1)[1] + "x"):
            self.assertEqual(
                self.api.get(f"/api/unsubscribe/{token}/").status_code, 404
            )
            self.assertEqual(self.api.post(f"/unsubscribe/{token}").status_code, 404)
        self.assertFalse(OptOut.objects.exists())

    def test_unsubscribed_before_or_during_a_mailout(self):
        for name in ("Innan", "Under", "Kvar"):
            self.registered(name)
        optout.opt_out("innan@example.com")
        mailout = self.draft()
        self.assertEqual(self.send(mailout).status_code, 202)
        optout.opt_out("UNDER@example.com ")
        run_mailouts()
        self.assertEqual([m.to for m in mail.outbox], [["kvar@example.com"]])
        self.assertEqual(mailout.recipients.filter(status=R.OPTED_OUT).count(), 2)
        mailout.refresh_from_db()
        self.assertEqual(mailout.status, "sent")

    def test_survives_erasure_and_is_exported(self):
        registration = self.registered("Berg")
        optout.opt_out("berg@example.com")
        export = build_family_export(registration.family)
        self.assertEqual(export["unsubscribed_addresses"], ["berg@example.com"])
        self.assertIn("unsubscribed_address", family_export_to_csv(export))
        registration.family.delete()
        self.registered("Berg")
        self.assertEqual(self.emails(), set())
        self.assertNotIn("berg", OptOut.objects.get().address_hash)

    def test_staff_cannot_unsubscribe_someone_from_the_preview(self):
        self.registered("Berg")
        body = self.post(self.draft(), "preview").data["example"]["body"]
        self.assertIn("https://t.example/unsubscribe/\u2026\n", body)


@with_mail(kind="lettermint", allows_bulk=True)
class LettermintReportTests(MailoutTestCase):
    def setUp(self):
        super().setUp()
        self.mail_provider.set_webhook_secret("whsec_x")
        self.mail_provider.save()
        self.registered("Berg")
        self.mailout = self.draft()
        self.send(self.mailout)
        run_mailouts()
        self.row = self.mailout.recipients.get()

    def report(self, event, *, age=0, secret="whsec_x", **data):
        body = json.dumps(
            {
                "id": "1",
                "event": event,
                "data": {
                    "recipient": "berg@example.com",
                    "metadata": {"recipient": str(self.row.pk)},
                    **data,
                },
            }
        )
        at = int(time.time()) - age
        digest = hmac.new(secret.encode(), f"{at}.{body}".encode(), "sha256")
        response = Client(enforce_csrf_checks=True).post(
            "/api/webhooks/lettermint/",
            body,
            content_type="application/json",
            headers={"X-Lettermint-Signature": f"t={at},v1={digest.hexdigest()}"},
        )
        self.row.refresh_from_db()
        return response.status_code

    def test_bounce(self):
        for _twice in range(2):
            self.assertEqual(self.report("message.hard_bounced"), 204)
            self.assertEqual((self.row.status, self.row.reason), ("failed", "bounced"))
        self.assertFalse(OptOut.objects.exists())

    def test_unsubscribed_or_complained_there(self):
        for event in ("message.unsubscribed", "message.spam_complaint"):
            with self.subTest(event):
                OptOut.objects.all().delete()
                self.assertEqual(self.report(event), 204)
                self.assertEqual(self.row.status, "sent")
                self.assertEqual(self.emails(), set())

    def test_held_back_there_because_unsubscribed(self):
        self.report("message.suppressed", reason="unsubscribe")
        self.assertEqual(self.row.status, "opted_out")
        self.assertEqual(self.emails(), set())

    def test_what_is_not_about_a_recipient_is_ignored(self):
        for data in (
            {"metadata": {}},
            {"metadata": []},
            {"metadata": {"recipient": 1}},
        ):
            self.assertEqual(self.report("message.hard_bounced", **data), 204)
        self.assertEqual(self.report("message.delivered"), 204)
        self.assertEqual(self.row.status, "sent")

    def test_only_genuine_and_recent_reports(self):
        self.assertEqual(self.report("message.hard_bounced", secret="other"), 403)
        self.assertEqual(self.report("message.hard_bounced", age=600), 403)
        self.mail_provider.set_webhook_secret("")
        self.mail_provider.save()
        self.assertEqual(self.report("message.hard_bounced", secret=""), 404)
        self.assertEqual(self.row.status, "sent")


@BULK
class PrivacyTests(MailoutTestCase):
    def test_export_scrub_and_erase(self):
        registration = self.registered("Berg")
        mailout = self.draft()
        self.send(mailout)
        run_mailouts()
        export = build_family_export(registration.family)
        self.assertEqual(export["mailouts"][0]["email"], "berg@example.com")
        self.assertIn("Snart dags", family_export_to_csv(export))
        scrub_family(registration.family)
        row = mailout.recipients.get()
        self.assertEqual((row.name, row.email, row.status), ("REDACTED", "", "sent"))
        registration.family.delete()
        self.assertEqual(mailout.recipients.count(), 0)


@BULK
class ReviewTests(MailoutTestCase):
    """What went wrong before a real mailout did."""

    def refuse(self, address, code, kind=smtplib.SMTPRecipientsRefused):
        """A server that refuses one address, and takes the rest."""
        real = LocmemBackend.send_messages

        def send(backend, messages):
            if messages[0].to == [address]:
                raise kind({address: (code, b"no")})
            return real(backend, messages)

        return patch.object(LocmemBackend, "send_messages", send)

    def three(self):
        for name in ("A", "B", "C"):
            self.registered(name)
        mailout = self.draft()
        self.send(mailout)
        return mailout

    def shown(self, mailout):
        return self.api.get(f"/api/mailouts/{mailout.pk}/").data

    def test_one_address_that_must_wait_does_not_hold_up_the_rest(self):
        mailout = self.three()
        with self.refuse("a@example.com", 450):
            run_mailouts()
            run_mailouts()
        self.assertEqual(len(mail.outbox), 2)
        late = mailout.recipients.get(status="pending")
        self.assertEqual((late.email, late.tries), ("a@example.com", 1))
        self.assertEqual(self.shown(mailout)["blocked"], "retrying")
        MailoutRecipient.objects.update(retry_at=timezone.now())
        run_mailouts()
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(self.shown(mailout)["status"], "sent")

    def test_a_mail_put_off_after_its_text_does_not_hold_up_the_rest(self):
        mailout = self.three()
        real = LocmemBackend.send_messages

        def send(backend, messages):
            if messages[0].to == ["a@example.com"]:
                raise smtplib.SMTPDataError(451, b"greylisted")
            return real(backend, messages)

        with patch.object(LocmemBackend, "send_messages", send):
            run_mailouts()
        self.assertEqual(len(mail.outbox), 2)
        late = mailout.recipients.get(status="pending")
        self.assertEqual((late.email, late.tries), ("a@example.com", 1))
        self.assertEqual(self.shown(mailout)["blocked"], "retrying")

    def test_an_address_is_not_tried_for_ever(self):
        mailout = self.three()
        with self.refuse("a@example.com", 450):
            for _ in range(sending.MAX_TRIES):
                MailoutRecipient.objects.update(retry_at=None)
                run_mailouts()
        self.assertEqual(mailout.recipients.get(status="failed").reason, "refused")
        self.assertEqual(self.shown(mailout)["status"], "sent")

    def test_a_refused_sender_fails_nobody(self):
        mailout = self.three()
        refused = smtplib.SMTPSenderRefused(550, b"no", "info@example.com")
        with patch(SEND, side_effect=refused) as send:
            run_mailouts()
        self.assertEqual(send.call_count, 1)
        self.assertEqual(self.shown(mailout)["results"], {"pending": 3})
        self.assertEqual(self.shown(mailout)["blocked"], "sender_refused")
        run_mailouts()
        self.assertEqual(self.shown(mailout)["results"], {"sent": 3})
        self.assertIsNone(self.shown(mailout)["blocked"])

    def test_again_to_those_who_missed_it_and_nobody_else(self):
        mailout = self.three()
        with self.refuse("a@example.com", 550):
            run_mailouts()
        unsure = mailout.recipients.get(email="b@example.com")
        MailoutRecipient.objects.filter(pk=unsure.pk).update(
            status="failed", reason="unknown"
        )
        mail.outbox.clear()
        self.assertEqual(self.shown(mailout)["can_retry"], 1)
        self.assertEqual(self.post(mailout, "retry").status_code, 202)
        run_mailouts()
        self.assertEqual([m.to for m in mail.outbox], [["a@example.com"]])
        self.assertEqual(self.post(mailout, "retry").status_code, 409)

    def test_text_nobody_has_looked_at_is_not_sent(self):
        self.registered("Berg")
        for change in ({"subject": "Nytt"}, {"body": "Nytt"}, {"language": "en"}):
            with self.subTest(change):
                mailout = self.draft()
                token = self.post(mailout, "preview").data["token"]
                Mailout.objects.filter(pk=mailout.pk).update(**change)
                response = self.post(mailout, "send", {"token": token})
                self.assertEqual(response.data["code"], "audience_changed")

    @override_settings(MAILOUT_SEND_LIMIT_MAX=1, MAILOUT_SEND_LIMIT_WINDOW_HOURS=4)
    def test_a_big_mailout_is_not_cut_off_while_it_is_moving(self):
        for name in ("A", "B", "C"):
            self.registered(name)
        mailout = self.draft()
        self.assertEqual(self.post(mailout, "preview").data["hours"], 8)
        self.send(mailout)
        run_mailouts()
        self.assertEqual(self.shown(mailout)["blocked"], "limit")
        Mailout.objects.update(queued_at=timezone.now() - timedelta(hours=30))
        EmailSendLog.objects.update(sent_at=timezone.now() - timedelta(hours=5))
        run_mailouts()
        self.assertEqual(self.shown(mailout)["results"], {"sent": 2, "pending": 1})
        EmailSendLog.objects.update(sent_at=timezone.now() - timedelta(hours=25))
        run_mailouts()
        self.assertEqual(self.shown(mailout)["results"], {"sent": 2, "failed": 1})

    def test_tests_are_logged_and_not_sent_to_those_who_said_no(self):
        mailout = self.draft()
        self.post(mailout, "test", {"to": "me@example.com"})
        logged = AuditLog.objects.get(action="mailout_test_sent")
        self.assertEqual(logged.details["to"], "m***@example.com")
        optout.opt_out("me@example.com")
        response = self.post(mailout, "test", {"to": "Me@example.com"})
        self.assertEqual(response.data["code"], "opted_out")
        self.assertEqual(len(mail.outbox), 1)

    def test_tests_are_limited(self):
        cache.clear()
        mailout = self.draft()
        with patch.object(TestMailThrottle, "get_rate", return_value="2/hour"):
            codes = [
                self.post(mailout, "test", {"to": "me@example.com"}).status_code
                for _ in range(3)
            ]
        self.assertEqual(codes, [200, 200, 429])

    def test_a_shared_address_is_in_both_families_exports(self):
        first = self.registered("A", email="delad@example.com")
        second = self.registered("B", email="delad@example.com")
        self.send(self.draft())
        run_mailouts()
        names = [
            [m["name"] for m in build_family_export(r.family)["mailouts"]]
            for r in (first, second)
        ]
        self.assertEqual(names, [["Aförälder"], [""]])
