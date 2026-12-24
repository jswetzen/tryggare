"""``GET /api/events/<id>/roster/`` — who is coming to this event, by family.

The read half of the event workspace in ``docs/roadmap/staff_ui_plan.md``
(step 2), and a prototype: it exists to find out whether coordinators prefer a
purpose-built screen to Django admin before more is moved. It writes nothing,
so removing it is deleting this module, its URL and the ``/roster`` route.

One row per *family*, not per person. A balance belongs to a booking, so a
per-person list would print the same debt once per family member and invite
adding it up.

Health text is neither returned nor selected (see ``_people_queryset``); the
screen does not need it, so there is no reveal to audit.
"""

from django.db.models import Exists, OuterRef, Prefetch, Q, Subquery, Sum
from django.shortcuts import get_object_or_404
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from config.permissions import model_permissions
from families.models import Attendee, Family, Parent
from registrations.models import BALANCE_FIELD, Payment, PaymentEvent, Registration
from registrations.services import AGE_MISMATCH_Q, _age_window_mismatch
from reports.services import age_on

from .models import Event, EventTicket, SessionTicket

# ``view_paymentevent`` is where accounts/roles.py draws the line between taking
# payment from the family at the door (Volontär) and browsing everyone's
# finances (Koordinator). This payload is the latter. A volunteer roster is a
# separate endpoint by decision D1a, not a trimmed version of this one.
RosterPermission = model_permissions(PaymentEvent, name="RosterPermission")

AWAITING = (
    Registration.Status.PENDING_VERIFICATION,
    Registration.Status.PENDING_REVIEW,
)
CANCELLED = Registration.Status.CANCELLED
# A NULL registration (staff-created or imported ticket) is a live ticket, so
# the null branch is spelled out rather than left to how SQL treats it.
LIVE_TICKET_Q = Q(registration__isnull=True) | ~Q(registration__status=CANCELLED)


class RosterPagination(PageNumberPagination):
    page_size = 25


def _tickets(event):
    """The event's tickets of both kinds, event passes and session tickets."""
    return (
        EventTicket.objects.filter(event=event),
        SessionTicket.objects.filter(session__event=event),
    )


def _family_has(tickets):
    return Exists(tickets.filter(attendee__family_id=OuterRef("pk")))


def _roster_queryset(event):
    registrations = Registration.objects.filter(event=event, family_id=OuterRef("pk"))
    event_tickets, session_tickets = _tickets(event)
    owed = (
        registrations.exclude(status=CANCELLED)
        .order_by()
        .annotate(_balance=Payment.balance_subquery())
        # Only debts: a credit on one booking must not hide a debt on another.
        .filter(_balance__gt=0)
        .values("family_id")
        .annotate(total=Sum("_balance"))
        .values("total")
    )
    return (
        Family.objects.filter(anonymized_at__isnull=True)
        .filter(
            Exists(registrations)
            | _family_has(event_tickets)
            | _family_has(session_tickets)
        )
        .annotate(owed=Subquery(owed, output_field=BALANCE_FIELD))
    )


def _search(families, event, text):
    """Every word must match something, so "Ella Lind" narrows rather than
    widens. Relations are reached through ``Exists`` to keep one row per family."""
    for word in text.split():
        families = families.filter(
            Q(last_name__icontains=word)
            | Exists(
                Attendee.objects.filter(family_id=OuterRef("pk")).filter(
                    Q(first_name__icontains=word) | Q(last_name__icontains=word)
                )
            )
            | Exists(
                Registration.objects.filter(
                    event=event, family_id=OuterRef("pk")
                ).filter(
                    Q(reference_code__icontains=word) | Q(contact_email__icontains=word)
                )
            )
        )
    return families


def _filters(event):
    event_tickets, session_tickets = _tickets(event)
    return {
        "owing": Q(owed__gt=0),
        "awaiting": Q(
            Exists(
                Registration.objects.filter(
                    event=event, family_id=OuterRef("pk"), status__in=AWAITING
                )
            )
        ),
        "age": Q(
            _family_has(event_tickets.filter(LIVE_TICKET_Q).filter(AGE_MISMATCH_Q))
        )
        | Q(_family_has(session_tickets.filter(LIVE_TICKET_Q).filter(AGE_MISMATCH_Q))),
    }


def _people_queryset(event):
    event_tickets, session_tickets = _tickets(event)
    return (
        Attendee.objects.select_related("child", "parent")
        .defer("child__allergies", "child__notes", "parent__allergies", "parent__notes")
        .prefetch_related(
            Prefetch(
                "event_tickets",
                queryset=event_tickets.select_related("ticket_type", "registration"),
                to_attr="roster_event_tickets",
            ),
            Prefetch(
                "session_tickets",
                queryset=session_tickets.select_related(
                    "ticket_type", "registration", "session"
                ).order_by("session__start_time"),
                to_attr="roster_session_tickets",
            ),
        )
        .order_by("first_name")
    )


def _ticket_payload(ticket, birthdate):
    ticket_type = ticket.ticket_type
    session = getattr(ticket, "session", None)
    cancelled = bool(ticket.registration and ticket.registration.status == CANCELLED)
    return {
        "id": str(ticket.id),
        # Null for a staff-created or imported ticket, which has no type.
        "type_name": ticket_type.name if ticket_type else None,
        "session_name": session.name if session else None,
        "cancelled": cancelled,
        "age_mismatch": bool(
            not cancelled
            and birthdate
            and ticket_type
            and any(_age_window_mismatch(birthdate, ticket_type))
        ),
    }


def _person_payload(attendee, event, guardian_only_ids):
    child = getattr(attendee, "child", None)
    birthdate = child.birthdate if child else None
    tickets = [*attendee.roster_event_tickets, *attendee.roster_session_tickets]
    return {
        "id": str(attendee.id),
        "name": str(attendee),
        "is_child": child is not None,
        "age": age_on(birthdate, event.start_date),
        "guardian_only": attendee.id in guardian_only_ids,
        "tickets": [_ticket_payload(ticket, birthdate) for ticket in tickets],
    }


def _booking_payload(registration):
    # A cancelled booking's unpaid amount is no longer owed by anyone, but a
    # credit on it is money to send back, so only the debt is dropped.
    balance = getattr(registration, Payment.BALANCE_ANNOTATION)
    if registration.status == CANCELLED and balance is not None and balance > 0:
        balance = None
    return {
        "id": str(registration.id),
        "reference_code": registration.reference_code,
        "status": registration.status,
        "contact_email": registration.contact_email,
        "balance": None if balance is None else str(balance),
    }


def _family_payload(family, event):
    guardian_only_ids = {
        parent.pk
        for registration in family.roster_registrations
        if registration.status != CANCELLED
        for parent in registration.guardian_only_parents.all()
    }
    people = [
        _person_payload(attendee, event, guardian_only_ids)
        for attendee in family.roster_people
    ]
    # Children first: they are who the question is nearly always about.
    people.sort(key=lambda person: not person["is_child"])
    return {
        "id": str(family.id),
        "name": family.last_name,
        "owed": None if family.owed is None else str(family.owed),
        "bookings": [_booking_payload(r) for r in family.roster_registrations],
        "people": people,
    }


class EventRosterView(APIView):
    """Paginated and searched in the database (decision D2: ~600 people).

    ``?search=`` matches names, reference code and contact email.
    ``?show=owing|awaiting|age`` narrows; ``counts`` says how many families each
    choice would give within the current search.
    """

    permission_classes = [RosterPermission]

    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        families = _search(
            _roster_queryset(event), event, request.query_params.get("search", "")
        )
        filters = _filters(event)
        counts = {"all": families.count()}
        for name, condition in filters.items():
            counts[name] = families.filter(condition).count()

        show = request.query_params.get("show", "")
        if show in filters:
            families = families.filter(filters[show])
        # Biggest debt first is the order that list is worked through.
        order = ("-owed", "last_name", "pk") if show == "owing" else ("last_name", "pk")

        families = families.order_by(*order).prefetch_related(
            Prefetch(
                "attendees",
                queryset=_people_queryset(event),
                to_attr="roster_people",
            ),
            Prefetch(
                "registrations",
                queryset=Registration.objects.filter(event=event)
                .annotate(**{Payment.BALANCE_ANNOTATION: Payment.balance_subquery()})
                .prefetch_related(
                    # Ids only: a full Parent row would carry health text.
                    Prefetch(
                        "guardian_only_parents", queryset=Parent.objects.only("pk")
                    )
                )
                .order_by("submitted_at"),
                to_attr="roster_registrations",
            ),
        )
        paginator = RosterPagination()
        page = paginator.paginate_queryset(families, request, view=self)
        return Response(
            {
                "count": paginator.page.paginator.count,
                "has_more": paginator.page.has_next(),
                "counts": counts,
                "results": [_family_payload(family, event) for family in page],
            }
        )
