"""The event page's API: overview, registration window, copy."""

import json
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from accounts.models import AdminUser
from accounts.roles import COORDINATOR, VOLUNTEER, grant
from assistant.models import AssistantConversation, LLMProvider
from assistant.tools import base_hash
from events import event_spec
from events.models import Event, Session, TicketType
from families.models import Family
from registrations.models import Registration
from registrations.tokens import generate_verification_token, hash_token

pytestmark = pytest.mark.django_db
STOCKHOLM = ZoneInfo("Europe/Stockholm")


def client_for(role):
    user = AdminUser.objects.create_user(f"user-{role}", "pw-12345678", name=role)
    client = APIClient()
    client.force_authenticate(grant(user, role))
    return client


@pytest.fixture
def coordinator():
    return client_for(COORDINATOR)


@pytest.fixture
def event():
    event = Event.objects.create(
        name="Camp", start_date=date(2027, 7, 1), end_date=date(2027, 7, 5)
    )
    Session.objects.create(
        event=event,
        name="Morning",
        start_time=datetime(2027, 7, 1, 9, tzinfo=STOCKHOLM),
        end_time=datetime(2027, 7, 1, 12, tzinfo=STOCKHOLM),
    )
    TicketType.objects.create(event=event, name="Pass", price=Decimal("500"))
    return event


def enable_assistant():
    provider = LLMProvider.load()
    provider.base_url = "http://localhost:11434/v1"
    provider.model = "test"
    provider.enabled = True
    provider.save()


def url(event, name):
    return f"/api/events/{event.pk}/{name}/"


def overview(client, event):
    response = client.get(url(event, "overview"))
    assert response.status_code == 200, response.data
    return response.json()


def test_overview_lists_the_setup(coordinator, event):
    body = overview(coordinator, event)
    assert [t["name"] for t in body["setup"]["ticket_types"]] == ["Pass"]
    assert [s["name"] for s in body["setup"]["sessions"]] == ["Morning"]
    assert body["draft"] is None
    assert body["registration_window_status"] == "not_configured"
    assert body["setup"]["check"]["errors"] == []


def test_overview_reports_a_problem_with_its_row(coordinator, event):
    TicketType.objects.filter(event=event).update(price=Decimal("-1"))
    [error] = overview(coordinator, event)["setup"]["check"]["errors"]
    assert "Pass" in error["row"]


def test_overview_counts_live_registrations_only(coordinator, event):
    for i, status in enumerate(["confirmed", "cancelled"]):
        Registration.objects.create(
            event=event,
            family=Family.objects.create(last_name=f"F{i}"),
            status=status,
            contact_email=f"f{i}@example.com",
            verification_token_hash=hash_token(generate_verification_token()),
        )
    assert overview(coordinator, event)["registrations"] == 1


def test_assistant_is_off_until_a_provider_is_enabled(coordinator, event):
    assert overview(coordinator, event)["assistant"]["status"] == "off"
    enable_assistant()
    assert overview(coordinator, event)["assistant"]["status"] == "ready"


def test_assistant_is_blocked_while_registration_is_open(coordinator, event):
    enable_assistant()
    coordinator.post(url(event, "registration-window"), {"action": "open"})
    assert overview(coordinator, event)["assistant"] == {
        "status": "blocked",
        "blockers": ["registration_open_on_target"],
    }


def store_draft(event, change):
    """A draft as the assistant leaves it: the saved spec with ``change`` made."""
    spec = json.loads(json.dumps(event_spec.export(event), default=str))
    change(spec)
    AssistantConversation.objects.create(
        event=event,
        user=AdminUser.objects.get(username=f"user-{COORDINATOR}"),
        draft={"spec": spec, "base": base_hash(event), "token": "t", "version": 1},
    )


def add_child_ticket(spec):
    [ticket] = spec["ticket_types"]
    spec["ticket_types"].append({**ticket, "key": "kid", "name": "Child"})
    ticket["price"] = "600.00"
    spec["sessions"] = []


def test_overview_shows_the_draft_and_marks_what_it_changes(coordinator, event):
    enable_assistant()
    store_draft(event, add_child_ticket)
    body = overview(coordinator, event)
    rows = {t["name"]: (t["price"], t["change"]) for t in body["setup"]["ticket_types"]}
    assert rows == {"Pass": ("600.00", "changed"), "Child": ("500.00", "added")}
    assert body["draft"] == {
        "stale": False,
        "usable": True,
        "removed": [{"kind": "sessions", "name": "Morning"}],
    }
    # Looking is not applying.
    assert event.ticket_types.get().price == Decimal("500")


def test_overview_falls_back_when_the_draft_no_longer_fits(coordinator, event):
    enable_assistant()
    store_draft(event, lambda spec: spec["ticket_types"][0].update(price="-1"))
    body = overview(coordinator, event)
    assert body["draft"]["usable"] is False
    assert body["setup"]["ticket_types"][0]["price"] == "500.00"


def test_open_registration_shows_what_is_live_not_the_draft(coordinator, event):
    enable_assistant()
    store_draft(event, add_child_ticket)
    coordinator.post(url(event, "registration-window"), {"action": "open"})
    body = overview(coordinator, event)
    assert body["draft"] is None
    assert [t["name"] for t in body["setup"]["ticket_types"]] == ["Pass"]


def test_times_without_an_offset_are_swedish_time(coordinator, event):
    response = coordinator.put(
        url(event, "registration-window"),
        {
            "registration_opens_at": "2027-01-10T09:00",
            "registration_closes_at": "2027-06-20T23:59",
        },
        format="json",
    )
    assert response.status_code == 200, response.data
    # Winter and summer offsets differ; the wall clock comes back as typed.
    assert response.json()["registration_opens_at"] == "2027-01-10T09:00:00+01:00"
    assert response.json()["registration_closes_at"] == "2027-06-20T23:59:00+02:00"


@pytest.mark.parametrize(
    "body",
    [
        {
            "registration_opens_at": "2027-06-20T09:00",
            "registration_closes_at": "2027-01-10T09:00",
        },
        {"registration_opens_at": "2027-06-20T09:00"},
    ],
)
def test_window_refuses_a_reversed_or_half_sent_pair(coordinator, event, body):
    response = coordinator.put(url(event, "registration-window"), body, format="json")
    assert response.status_code == 400
    assert "registration_closes_at" in response.json()


def test_open_now_drops_a_deadline_that_has_passed(coordinator, event):
    event.registration_closes_at = timezone.now() - timedelta(days=1)
    event.save()
    body = coordinator.post(url(event, "registration-window"), {"action": "open"})
    assert body.json()["registration_window_status"] == "open"
    assert body.json()["registration_closes_at"] is None


def test_open_now_keeps_a_deadline_to_come(coordinator, event):
    event.registration_closes_at = closes = timezone.now() + timedelta(days=9)
    event.save()
    coordinator.post(url(event, "registration-window"), {"action": "open"})
    event.refresh_from_db()
    assert event.registration_closes_at == closes


@pytest.mark.parametrize("opened", [None, timedelta(days=-1), timedelta(days=1)])
def test_close_now_closes(coordinator, event, opened):
    event.registration_opens_at = opened and timezone.now() + opened
    event.save()
    body = coordinator.post(url(event, "registration-window"), {"action": "close"})
    assert body.json()["registration_window_status"] == "closed"


def test_unknown_action_changes_nothing(coordinator, event):
    response = coordinator.post(url(event, "registration-window"), {"action": "x"})
    assert response.status_code == 400
    event.refresh_from_db()
    assert event.registration_opens_at is None


def test_copy_moves_the_setup_to_the_new_date(coordinator, event):
    response = coordinator.post(
        url(event, "copy"), {"name": "Camp 2028", "start_date": "2028-07-01"}
    )
    assert response.status_code == 201, response.data
    copy = Event.objects.get(pk=response.json()["id"])
    assert (copy.name, copy.end_date) == ("Camp 2028", date(2028, 7, 5))
    assert copy.ticket_types.get().name == "Pass"
    assert copy.cloned_from == event


def test_copy_of_a_broken_setup_says_why(coordinator, event):
    TicketType.objects.filter(event=event).update(price=Decimal("-1"))
    response = coordinator.post(
        url(event, "copy"), {"name": "Camp 2028", "start_date": "2028-07-01"}
    )
    assert response.status_code == 409
    assert response.json()["error"]
    assert Event.objects.count() == 1


def test_create_refuses_an_end_before_the_start(coordinator):
    body = {"name": "New", "start_date": "2027-07-05", "end_date": "2027-07-01"}
    assert "end_date" in coordinator.post("/api/events/", body).json()
    body["end_date"] = "2027-07-06"
    assert coordinator.post("/api/events/", body).status_code == 201


def test_volunteer_gets_none_of_it(event):
    volunteer = client_for(VOLUNTEER)
    assert volunteer.get(url(event, "overview")).status_code == 403
    for name in ("registration-window", "copy"):
        assert volunteer.post(url(event, name), {}).status_code == 403


def test_signed_out_gets_none_of_it(event):
    assert APIClient().get(url(event, "overview")).status_code in (401, 403)
