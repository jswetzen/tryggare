"""GET /api/events/<id>/roster/ — the coordinator's family list."""

from datetime import date
from decimal import Decimal

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from accounts.models import AdminUser
from accounts.roles import COORDINATOR, VOLUNTEER, grant
from events.models import Event, EventTicket, Session, SessionTicket, TicketType
from families.models import Child, Family, Parent
from registrations.models import Payment, PaymentEvent, Registration
from registrations.tokens import generate_verification_token, hash_token

pytestmark = pytest.mark.django_db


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
    return Event.objects.create(
        name="Camp", start_date=date(2027, 7, 1), end_date=date(2027, 7, 5)
    )


@pytest.fixture
def child_type(event):
    return TicketType.objects.create(
        event=event,
        name="Barn 0-12",
        price=Decimal("500"),
        min_birthdate=date(2014, 7, 2),
    )


def book(
    event,
    last_name,
    *,
    child="Ella",
    birthdate=date(2018, 1, 1),
    ticket_type=None,
    status=Registration.Status.CONFIRMED,
    amount=None,
    received=None,
    family=None,
):
    family = family or Family.objects.create(last_name=last_name)
    registration = Registration.objects.create(
        event=event,
        family=family,
        status=status,
        contact_email=f"{last_name.lower()}@example.com",
        verification_token_hash=hash_token(generate_verification_token()),
    )
    attendee = Child.objects.create(
        family=family,
        first_name=child,
        last_name=last_name,
        birthdate=birthdate,
        allergies="SECRET-NUTS",
        health_consent_status=Child.HealthConsentStatus.GRANTED,
    )
    EventTicket.objects.create(
        attendee=attendee,
        event=event,
        ticket_type=ticket_type,
        registration=registration,
    )
    if amount is not None:
        payment = Payment.objects.create(
            registration=registration, amount=Decimal(amount)
        )
        if received is not None:
            PaymentEvent.objects.create(
                payment=payment,
                kind=PaymentEvent.Kind.RECEIVED,
                amount=Decimal(received),
            )
    return registration


def fetch(client, event, **params):
    response = client.get(f"/api/events/{event.id}/roster/", params)
    assert response.status_code == 200, response.content
    return response.json()


def names(body):
    return [family["name"] for family in body["results"]]


def test_only_roles_that_may_browse_finances_can_read_it(event, coordinator):
    url = f"/api/events/{event.id}/roster/"
    assert APIClient().get(url).status_code in (401, 403)
    assert client_for(VOLUNTEER).get(url).status_code == 403
    assert coordinator.get(url).status_code == 200


def test_shows_age_ticket_and_balance_together(event, child_type, coordinator):
    book(
        event,
        "Lind",
        birthdate=date(2014, 6, 30),
        ticket_type=child_type,
        amount="900",
        received="400",
    )
    (family,) = fetch(coordinator, event)["results"]
    (person,) = family["people"]
    assert person["name"] == "Ella Lind"
    assert person["age"] == 13
    assert person["tickets"][0]["type_name"] == "Barn 0-12"
    assert person["tickets"][0]["age_mismatch"] is True
    assert family["owed"] == "500.00"
    assert family["bookings"][0]["balance"] == "500.00"


def test_never_returns_health_text(event, coordinator):
    book(event, "Lind")
    with CaptureQueriesContext(
        connection,
    ) as queries:
        response = coordinator.get(f"/api/events/{event.id}/roster/")
    assert b"SECRET-NUTS" not in response.content
    assert not any("allergies" in q["sql"] for q in queries.captured_queries)


def test_search_requires_every_word_and_keeps_one_row_per_family(event, coordinator):
    lind = book(event, "Lind", child="Ella", amount="900", received="400")
    Parent.objects.create(family=lind.family, first_name="Eva", last_name="Lind")
    book(event, "Berg", child="Ella")

    body = fetch(coordinator, event, search="ella lind")
    assert names(body) == ["Lind"]
    # The balance survives a search that matches several people in the family.
    assert fetch(coordinator, event, search="lind")["results"][0]["owed"] == "500.00"
    assert names(fetch(coordinator, event, search=lind.reference_code)) == ["Lind"]
    assert names(fetch(coordinator, event, search="berg@example")) == ["Berg"]


def test_owing_is_sorted_by_debt_and_ignores_cancelled_bookings(event, coordinator):
    book(event, "Alm", amount="100")
    book(event, "Berg", amount="900")
    book(event, "Dahl", amount="500", received="500")
    book(event, "Ek", amount="700", status=Registration.Status.CANCELLED)

    body = fetch(coordinator, event, show="owing")
    assert names(body) == ["Berg", "Alm"]
    assert body["counts"] == {"all": 4, "owing": 2, "awaiting": 0, "age": 0}
    cancelled = fetch(coordinator, event, search="ek@example")["results"][0]
    assert cancelled["owed"] is None
    assert cancelled["bookings"][0]["balance"] is None


def test_a_credit_does_not_hide_a_debt_on_another_booking(event, coordinator):
    first = book(event, "Lind", amount="100", received="600")
    book(event, "Lind", child="Olle", amount="300", family=first.family)
    (family,) = fetch(coordinator, event, show="owing")["results"]
    assert family["owed"] == "300.00"
    assert sorted(b["balance"] for b in family["bookings"]) == ["-500.00", "300.00"]


def test_awaiting_filter(event, coordinator):
    book(event, "Alm")
    book(event, "Berg", status=Registration.Status.PENDING_REVIEW)
    assert names(fetch(coordinator, event, show="awaiting")) == ["Berg"]


def test_age_filter_agrees_with_the_flag_and_skips_cancelled(
    event, child_type, coordinator
):
    too_old = {"birthdate": date(2010, 1, 1), "ticket_type": child_type}
    book(event, "Alm", ticket_type=child_type)
    book(event, "Berg", **too_old)
    book(event, "Ek", status=Registration.Status.CANCELLED, **too_old)

    assert names(fetch(coordinator, event, show="age")) == ["Berg"]
    flagged = [
        family["name"]
        for family in fetch(coordinator, event)["results"]
        if any(t["age_mismatch"] for p in family["people"] for t in p["tickets"])
    ]
    assert flagged == ["Berg"]


def test_includes_imported_and_session_tickets_but_not_other_events(
    event, child_type, coordinator
):
    session = Session.objects.create(
        event=event,
        name="Saturday",
        start_time="2027-07-03T08:00Z",
        end_time="2027-07-03T10:00Z",
    )
    imported = Family.objects.create(last_name="Import")
    child = Child.objects.create(
        family=imported,
        first_name="Ida",
        last_name="Import",
        birthdate=date(2010, 1, 1),
    )
    SessionTicket.objects.create(
        attendee=child, session=session, ticket_type=child_type
    )
    Parent.objects.create(family=imported, first_name="Per", last_name="Import")
    other = Event.objects.create(
        name="Other", start_date=date(2028, 1, 1), end_date=date(2028, 1, 2)
    )
    book(other, "Elsewhere", amount="100")

    (family,) = fetch(coordinator, event)["results"]
    assert family["bookings"] == []
    assert family["owed"] is None
    ida, per = family["people"]
    assert ida["tickets"][0]["session_name"] == "Saturday"
    assert per["tickets"] == []
    # A ticket with no registration still counts as live for the age check.
    assert names(fetch(coordinator, event, show="age")) == ["Import"]


def test_marks_guardians_who_are_not_attending(event, coordinator):
    registration = book(event, "Lind")
    parent = Parent.objects.create(
        family=registration.family, first_name="Eva", last_name="Lind"
    )
    registration.guardian_only_parents.add(parent)
    (family,) = fetch(coordinator, event)["results"]
    assert [p["guardian_only"] for p in family["people"]] == [False, True]


def test_pages_in_the_database_with_a_flat_query_count(event, coordinator):
    def query_count():
        with CaptureQueriesContext(connection) as queries:
            fetch(coordinator, event)
        return len(queries)

    book(event, "Fam00", amount="100")
    query_count()  # The first request also loads the user's permissions.
    one_family = query_count()
    for number in range(1, 30):
        book(event, f"Fam{number:02}", amount="100")
    assert query_count() == one_family

    first = fetch(coordinator, event)
    second = fetch(coordinator, event, page=2)
    assert (first["count"], len(first["results"]), first["has_more"]) == (30, 25, True)
    assert (len(second["results"]), second["has_more"]) == (5, False)
