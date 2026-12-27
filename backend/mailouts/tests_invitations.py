"""The safeguards a mail provider's rules ask for: consent, sender, pause."""

import re
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AdminUser
from events.models import Event
from families.dsar import build_family_export, family_export_to_csv, scrub_family
from families.models import Family, Parent
from notifications.testing import with_mail
from registrations.models import Registration

from . import health, invitations, optout
from .models import InvitationConsent, Mailout, MailoutRecipient, OptOut
from .sending import run_mailouts
from .tests import BULK, MailoutTestCase

R = MailoutRecipient.Status


def consent(email, name="Kim", **fields):
    now = timezone.now()
    return InvitationConsent.objects.create(
        address_hash=optout.hash_address(email),
        email=email,
        name=name,
        event_name="Förra lägret",
        wording="Ja",
        **{"consented_at": now, "confirmed_at": now, **fields},
    )


@BULK
@override_settings(FRONTEND_BASE_URL="https://t.example", DATA_CONTROLLER_NAME="Kyrkan")
class AskingTests(TestCase):
    def setUp(self):
        cache.clear()
        today = timezone.localdate()
        self.event = Event.objects.create(
            name="Lägret",
            start_date=today,
            end_date=today,
            registration_opens_at=timezone.now() - timedelta(days=1),
        )

    def register(self, email="anna@example.com", **fields):
        response = APIClient().post(
            "/api/registrations/",
            {
                "event": str(self.event.pk),
                "contact_email": email,
                "parents": [
                    {
                        "first_name": "Anna",
                        "phone": "070-123 45 67",
                        "relationship_type": "Mother",
                    }
                ],
                **fields,
            },
            format="json",
            headers={"Accept-Language": "sv"},
        )
        self.assertEqual(response.status_code, 201, response.data)
        return Registration.objects.latest("submitted_at")

    def confirm(self):
        link = re.search(r"/register/verify/(\S+)", mail.outbox[-1].body)[1]
        response = APIClient().get(f"/api/registrations/verify/{link}/")
        self.assertEqual(response.status_code, 200)

    def asked(self):
        spec = APIClient().get(f"/api/registrations/events/{self.event.pk}/").data
        return spec["invitation_question"]

    def test_the_record_is_what_was_asked_once_the_address_is_confirmed(self):
        registration = self.register(wants_invitations=True)
        self.assertFalse(InvitationConsent.objects.exists())
        self.confirm()
        kept = InvitationConsent.objects.get()
        asked = self.asked()["sv"]
        self.assertIn("Kyrkan", asked["label"])
        self.assertEqual(kept.wording, f"{asked['label']}\n{asked['help']}")
        self.assertEqual((kept.email, kept.name), ("anna@example.com", "Anna"))
        self.assertEqual(kept.event_name, "Lägret")
        self.assertEqual(kept.consented_at, registration.submitted_at)
        self.assertGreater(kept.confirmed_at, kept.consented_at)

    def test_nothing_is_kept_without_a_yes(self):
        self.register()
        self.confirm()
        self.assertFalse(InvitationConsent.objects.exists())

    def test_not_asked_where_mailouts_cannot_be_sent(self):
        self.mail_provider.allows_bulk = False
        self.mail_provider.save()
        self.assertIsNone(self.asked())
        self.register(wants_invitations=True)
        self.confirm()
        self.assertFalse(InvitationConsent.objects.exists())

    def test_a_new_yes_replaces_an_earlier_no(self):
        optout.opt_out("anna@example.com")
        self.register()
        self.confirm()
        self.assertTrue(OptOut.objects.exists())
        Registration.objects.all().delete()
        self.register(wants_invitations=True)
        self.assertTrue(OptOut.objects.exists())
        self.confirm()
        self.assertEqual(invitations.valid().count(), 1)


@BULK
@override_settings(FRONTEND_BASE_URL="https://t.example")
class InvitationTests(MailoutTestCase):
    def invitation(self, **fields):
        return self.draft(
            kind="invitation", body="Hej {name}! Anmäl dig: {link}", **fields
        )

    def test_only_to_those_who_agreed_and_are_not_coming(self):
        self.registered("Kommer")
        consent("Kommer@example.com")
        self.registered("Avbokad", status="cancelled")
        consent("avbokad@example.com")
        self.registered("Aldrig")
        consent("nej@example.com")
        optout.opt_out("nej@example.com")
        consent("gammal@example.com", consented_at=timezone.now() - timedelta(1100))
        consent("ja@example.com", name="Jo")
        mailout = self.invitation()
        self.assertEqual(self.send(mailout).status_code, 202)
        run_mailouts()
        self.assertEqual(
            {m.to[0] for m in mail.outbox}, {"avbokad@example.com", "ja@example.com"}
        )
        body = next(m.body for m in mail.outbox if m.to == ["ja@example.com"])
        self.assertIn("Hej Jo! Anmäl dig: https://t.example/register/", body)
        self.assertIn("sagt ja till inbjudningar", body)
        self.assertIn("https://t.example/unsubscribe/", body)
        self.assertTrue(body.endswith("Lägret\nVägen 1, 123 45 Orten\n"))
        listed = self.api.get(f"/api/mailouts/{mailout.pk}/recipients/").data
        self.assertEqual({r["family"] for r in listed}, {""})

    def test_the_audience_shown_is_the_one_mailed(self):
        consent("ja@example.com")
        self.registered("Berg")
        found = self.api.post(
            f"/api/mailouts/events/{self.event.pk}/audience/",
            {"kind": "invitation"},
            format="json",
        ).data
        self.assertEqual([r["email"] for r in found["reachable"]], ["ja@example.com"])
        self.assertIn("agreed to get invitations", found["sentence"])

    def test_information_is_closed_a_month_after_the_event(self):
        self.registered("Berg")
        consent("ja@example.com")
        for days, code in ((30, None), (31, "event_over")):
            with self.subTest(days):
                Event.objects.update(
                    end_date=timezone.localdate() - timedelta(days=days)
                )
                self.event.refresh_from_db()
                response = self.send(self.draft())
                self.assertEqual(response.data.get("code"), code)
        described = self.api.get(f"/api/mailouts/events/{self.event.pk}/audience/")
        self.assertTrue(described.data["information_closed"])
        self.assertEqual(self.send(self.invitation()).status_code, 202)

    def test_no_mailout_without_a_postal_address(self):
        self.registered("Berg")
        self.mail_provider.postal_address = " "
        self.mail_provider.save()
        self.assertEqual(self.send(self.draft()).data["code"], "no_postal_address")

    def test_outlives_the_family_but_not_an_erasure(self):
        family = self.registered("Berg", status="cancelled").family
        consent("berg@example.com")
        self.send(self.invitation())
        run_mailouts()
        export = build_family_export(family)
        self.assertEqual(export["invitation_consents"][0]["agreed_at"], "Förra lägret")
        self.assertEqual(export["mailouts"][0]["email"], "berg@example.com")
        self.assertIn("Förra lägret", family_export_to_csv(export))

        other = self.registered("Dal").family
        consent("dal@example.com")
        scrub_family(other)
        self.assertEqual(invitations.valid().count(), 2)

        boss = AdminUser.objects.create_superuser(username="boss", password="pw")
        self.api.force_authenticate(boss)
        response = self.api.post(f"/api/families/{family.pk}/erase/")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(Family.objects.filter(pk=family.pk).exists())
        self.assertEqual(InvitationConsent.objects.get().email, "dal@example.com")
        self.assertFalse(MailoutRecipient.objects.exclude(email="").exists())

    def test_purge(self):
        now = timezone.now()
        consent("gammal@example.com", consented_at=now - timedelta(days=1100))
        consent("ny@example.com")
        for email, days in (("nej@example.com", 400), ("nyss@example.com", 10)):
            consent(email)
            optout.opt_out(email)
            OptOut.objects.filter(address_hash=optout.hash_address(email)).update(
                created_at=now - timedelta(days=days)
            )
        for days in (400, 10):
            MailoutRecipient.objects.create(
                mailout=self.invitation(queued_at=now - timedelta(days=days)),
                name="Kim",
                email="ny@example.com",
                status=R.SENT,
            )
        invitations.purge()
        self.assertEqual(
            set(InvitationConsent.objects.values_list("email", flat=True)),
            {"ny@example.com", "nyss@example.com"},
        )
        self.assertEqual(OptOut.objects.count(), 2)
        self.assertEqual(MailoutRecipient.objects.exclude(email="").count(), 1)


@with_mail(allows_bulk=True)
class PauseTests(MailoutTestCase):
    def rows(self, count, **fields):
        mailout = self.draft(status=Mailout.Status.SENT)
        MailoutRecipient.objects.bulk_create(
            MailoutRecipient(
                mailout=mailout,
                name="x",
                email="x@example.com",
                **{"status": R.SENT, "attempted_at": timezone.now(), **fields},
            )
            for _i in range(count)
        )

    def bounced(self, count, **fields):
        self.rows(count, status=R.FAILED, reason="bounced", **fields)

    def reason(self):
        health.check()
        self.mail_provider.refresh_from_db()
        paused = self.mail_provider.mailouts_paused
        return self.mail_provider.pause_reason if paused else None

    def test_bounces(self):
        self.bounced(2)
        self.assertIsNone(self.reason())
        self.rows(57)
        self.bounced(1)
        self.assertIsNone(self.reason())  # 3 of 60
        self.bounced(1)
        self.assertEqual(self.reason(), "bounces")

    def test_complaints(self):
        self.rows(1999)
        self.rows(1, complained=True)
        self.assertIsNone(self.reason())
        self.rows(1, complained=True)
        self.assertEqual(self.reason(), "complaints")

    def test_old_ones_and_dealt_with_ones_do_not_count(self):
        now = timezone.now()
        self.bounced(10, attempted_at=now - timedelta(days=31))
        self.assertIsNone(self.reason())
        self.bounced(10, attempted_at=now - timedelta(minutes=1))
        self.mail_provider.resumed_at = now
        self.mail_provider.save()
        self.assertIsNone(self.reason())

    def test_a_pause_holds_back_the_rest_and_nothing_else(self):
        for name in ("Berg", "Dal"):
            self.registered(name)
        mailout = self.draft()
        self.send(mailout)
        self.mail_provider.mailouts_paused = True
        self.mail_provider.save()
        run_mailouts()
        self.assertEqual(mail.outbox, [])
        shown = self.api.get(f"/api/mailouts/{mailout.pk}/").data
        self.assertEqual((shown["status"], shown["blocked"]), ("sending", "paused"))
        self.assertEqual(self.send(self.draft()).data["code"], "paused")
        self.mail_provider.mailouts_paused = False
        self.mail_provider.save()
        run_mailouts()
        self.assertEqual(len(mail.outbox), 2)

    def test_a_report_can_pause(self):
        from .lettermint import handle

        self.registered("Berg")
        mailout = self.draft()
        self.send(mailout)
        run_mailouts()
        row = mailout.recipients.get()
        data = {"recipient": row.email, "metadata": {"recipient": str(row.pk)}}
        with patch.object(health, "logger"):
            handle({"event": "message.spam_complaint", "data": data})
        self.mail_provider.refresh_from_db()
        self.assertTrue(self.mail_provider.mailouts_paused)


@BULK
@override_settings(FRONTEND_BASE_URL="https://t.example", DATA_CONTROLLER_NAME="Kyrkan")
class SignupPageTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient(headers={"Accept-Language": "sv"})

    def ask(self, email="anna@example.com", name="Anna"):
        return self.client.post(
            "/api/invitations/", {"name": name, "email": email}, format="json"
        )

    def token(self):
        return re.search(r"https://t\.example/invitations#(\S+)", mail.outbox[-1].body)[
            1
        ]

    def confirm(self, token):
        return self.client.post(
            "/api/invitations/confirm/", {"token": token}, format="json"
        )

    def test_the_record_says_when_how_and_to_what(self):
        optout.opt_out("anna@example.com")
        self.assertEqual(self.ask().status_code, 202)
        self.assertFalse(InvitationConsent.objects.exists())
        self.assertTrue(OptOut.objects.exists())
        self.assertIn("Kyrkan", mail.outbox[0].body)
        self.assertEqual(self.confirm(self.token()).status_code, 200)
        kept = invitations.valid().get()
        shown = self.client.get("/api/invitations/").data
        self.assertEqual(kept.wording, f"{shown['label']}\n{shown['help']}")
        self.assertIn("Kyrkan", kept.wording)
        self.assertEqual(kept.source, InvitationConsent.Source.WEBSITE)
        self.assertEqual((kept.email, kept.name), ("anna@example.com", "Anna"))
        self.assertEqual((kept.event, kept.event_name), (None, ""))
        self.assertGreater(kept.confirmed_at, kept.consented_at)

    def test_a_link_that_is_old_or_not_ours_saves_nothing(self):
        self.ask()
        token = self.token()
        self.assertEqual(self.confirm(token[:-2] + "xx").status_code, 410)
        self.assertEqual(self.confirm("").status_code, 410)
        with patch(
            "django.core.signing.time.time",
            return_value=timezone.now().timestamp() + 49 * 3600,
        ):
            self.assertEqual(self.confirm(token).status_code, 410)
        self.assertFalse(InvitationConsent.objects.exists())

    def test_an_address_gets_few_mails_and_the_answer_does_not_tell(self):
        consent("anna@example.com")
        answers = [self.ask() for _ in range(5)]
        self.assertEqual(
            {(a.status_code, str(a.data)) for a in answers}, {(202, "{'sent': True}")}
        )
        self.assertEqual(len(mail.outbox), 3)
        self.assertEqual(self.ask("bo@example.com").status_code, 202)
        self.assertEqual(len(mail.outbox), 4)

    def test_says_so_when_the_mail_could_not_be_sent(self):
        with (
            patch("mailouts.signup.send_transactional_email", side_effect=OSError),
            self.assertLogs("mailouts.signup", "ERROR"),
        ):
            self.assertEqual(self.ask().status_code, 503)

    @override_settings(EMAIL_SEND_BUDGET_MAX=4)
    def test_leaves_room_for_mail_about_registrations(self):
        codes = [self.ask(f"p{i}@example.com").status_code for i in range(4)]
        self.assertEqual(codes, [202, 202, 202, 503])

    def test_closed_where_mailouts_cannot_be_sent(self):
        self.mail_provider.allows_bulk = False
        self.mail_provider.save()
        self.assertEqual(self.client.get("/api/invitations/").status_code, 404)
        self.assertEqual(self.ask().status_code, 404)
        self.assertEqual(mail.outbox, [])

    def test_needs_a_name_and_a_real_address(self):
        self.assertEqual(self.ask(name="").status_code, 400)
        self.assertEqual(self.ask(email="anna").status_code, 400)

    def test_staff_get_the_link_and_a_qr_code(self):
        url = "/api/mailouts/signup-page/"
        self.assertEqual(self.client.get(url).status_code, 403)
        self.client.force_authenticate(
            AdminUser.objects.create_superuser("chef", password="x")
        )
        data = self.client.get(url).data
        self.assertEqual(data["url"], "https://t.example/invitations")
        self.assertTrue(data["qr"].startswith("data:image/png;base64,"))


@with_mail(allows_bulk=True)
class ErasingAndGreetingTests(MailoutTestCase):
    def test_deleting_a_consent_in_the_admin_stops_its_mail(self):
        boss = Client()
        boss.force_login(AdminUser.objects.create_superuser("chef", password="x"))
        listing = reverse("admin:mailouts_invitationconsent_changelist")
        for many in (False, True):
            with self.subTest(many=many):
                kept = consent("vera@example.com")
                mailout = self.draft(kind=Mailout.Kind.INVITATION)
                self.assertEqual(self.send(mailout).status_code, 202)
                if many:
                    data = {
                        "action": "delete_selected",
                        "_selected_action": [kept.pk],
                        "post": "yes",
                    }
                    boss.post(listing, data)
                else:
                    boss.post(
                        reverse(
                            "admin:mailouts_invitationconsent_delete", args=[kept.pk]
                        ),
                        {"post": "yes"},
                    )
                self.assertFalse(InvitationConsent.objects.exists())
                run_mailouts()
                self.assertEqual(mail.outbox, [])
                row = mailout.recipients.get()
                self.assertEqual((row.name, row.email), ("REDACTED", ""))

    def test_greets_the_parent_whose_address_it_is(self):
        registration = self.registered("Berg")
        registration.invitation_wording = "Ja"
        registration.submitted_at = registration.verified_at = timezone.now()
        for name, email in (("Per", ""), ("Anna", "BERG@example.com")):
            Parent.objects.create(
                family=registration.family, first_name=name, last_name="B", email=email
            )
        invitations.record(registration)
        self.assertEqual(InvitationConsent.objects.get().name, "Anna")
        Parent.objects.filter(first_name="Anna").update(email="")
        Parent.objects.filter(first_name="Bergförälder").delete()
        invitations.record(registration)
        self.assertEqual(InvitationConsent.objects.get().name, "Anna & Per")
