"""Who a mailout goes to.

``FIELDS`` is the only place a filter field is defined: its choices, its test
and its words. ``people`` turns a filter into tickets' holders, ``recipients``
turns those into addresses, and everything else (count, preview, send) goes
through these two.

Several choices in one field mean "or"; different fields mean "and". A choice
that no longer exists raises ``BrokenFilter``: ignoring it would silently widen
the filter to people nobody chose.

No health data, and no extras' *choices*: "gluten-free" is one, and says
something about health.
"""

import hashlib
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, field

from django.utils.translation import gettext as _
from django.utils.translation import gettext_lazy

from checkins.models import CheckInRecord
from events.models import Event, EventTicket, SessionTicket
from families.models import Family, Parent
from registrations.models import Payment, Registration, RegistrationExtra

from . import invitations
from .models import Mailout
from .optout import opted_out

S = Registration.Status

# The value for tickets staff added or an import brought in.
NO_REGISTRATION = "none"


class BrokenFilter(ValueError):
    """The filter names a field or a choice that does not exist (any more)."""


@dataclass(frozen=True)
class Holding:
    """One ticket at the event, with what the fields need to know about it."""

    attendee_id: object
    family_id: object
    registration: Registration | None
    ticket_type: str | None
    session: str | None  # None for a pass, which covers every session.
    extras: frozenset
    checked_in: frozenset  # Sessions of the event this person checked in to.

    @property
    def status(self):
        return self.registration.status if self.registration else NO_REGISTRATION


@dataclass(frozen=True)
class Field:
    key: str
    label: object
    # Event -> [(value, label)]
    choices: Callable
    # (Holding, chosen values, all criteria) -> bool
    test: Callable
    # Choice -> its "who ..." phrase, or None where ``phrase`` joins the labels.
    words: Callable | None = None
    phrase: Callable | None = None

    def clause(self, event, values) -> str:
        """What follows "who": several choices mean any of them."""
        if self.words:
            words = self.words()
            return _either(words[value] for value in values)
        labels = dict(self.choices(event))
        return self.phrase(_either(labels[value] for value in values))


def _status_choices(event):
    return [
        (S.CONFIRMED, _("Confirmed")),
        (S.PENDING_PAYMENT, _("Waiting for payment")),
        (S.PENDING_REVIEW, _("Waiting for review")),
        (S.CANCELLED, _("Has cancelled")),
        (NO_REGISTRATION, _("Added by staff or import")),
    ]


def _status_words():
    return {
        S.CONFIRMED: _("has a confirmed registration"),
        S.PENDING_PAYMENT: _("has a registration waiting for payment"),
        S.PENDING_REVIEW: _("has a registration waiting for review"),
        S.CANCELLED: _("has cancelled"),
        NO_REGISTRATION: _("was added by staff or import"),
    }


def _payment_choices(event):
    return [
        ("unpaid", _("Not paid in full")),
        ("paid", _("Paid in full")),
        ("free", _("Nothing to pay")),
    ]


def _payment_words():
    return {
        "unpaid": _("has not paid in full"),
        "paid": _("has paid in full"),
        "free": _("has nothing to pay"),
    }


def _payment_state(holding):
    balance = getattr(holding.registration, Payment.BALANCE_ANNOTATION, None)
    if balance is None:
        return "free"
    return "unpaid" if balance > 0 else "paid"


def _attendance_choices(event):
    return [("in", _("Checked in")), ("out", _("Not checked in"))]


def _attendance_words():
    return {"in": _("has checked in"), "out": _("has not checked in")}


def _attended(holding, values, criteria):
    sessions = set(criteria.get("session", ()))
    seen = holding.checked_in & sessions if sessions else holding.checked_in
    return ("in" if seen else "out") in values


FIELDS = {
    f.key: f
    for f in (
        Field(
            "session",
            gettext_lazy("Session"),
            lambda event: [(str(s.pk), s.name) for s in event.sessions.all()],
            lambda h, values, _criteria: h.session is None or h.session in values,
            phrase=lambda names: _("has a ticket to %(names)s") % {"names": names},
        ),
        Field(
            "ticket_type",
            gettext_lazy("Ticket type"),
            lambda event: [(str(t.pk), t.name) for t in event.ticket_types.all()],
            lambda h, values, _criteria: h.ticket_type in values,
            phrase=lambda names: _("has the ticket type %(names)s") % {"names": names},
        ),
        Field(
            "extra",
            gettext_lazy("Extra"),
            lambda event: [(str(e.pk), e.name) for e in event.extras.all()],
            lambda h, values, _criteria: bool(h.extras & set(values)),
            phrase=lambda names: _("has added %(names)s") % {"names": names},
        ),
        Field(
            "status",
            gettext_lazy("Registration"),
            _status_choices,
            lambda h, values, _criteria: h.status in values,
            words=_status_words,
        ),
        Field(
            "payment",
            gettext_lazy("Payment"),
            _payment_choices,
            lambda h, values, _criteria: _payment_state(h) in values,
            words=_payment_words,
        ),
        Field(
            "attendance",
            gettext_lazy("Attendance"),
            _attendance_choices,
            _attended,
            words=_attendance_words,
        ),
    )
}


def presets(event) -> list[dict]:
    """Ready-made filters. The event's sessions are choices, not presets."""
    return [
        {"key": "everyone", "name": _("Everyone at the event"), "criteria": {}},
        {
            "key": "unpaid",
            "name": _("Not paid in full"),
            "criteria": {"payment": ["unpaid"]},
        },
    ]


def describe_fields(event) -> list[dict]:
    return [
        {
            "key": f.key,
            "label": str(f.label),
            "choices": [{"value": v, "label": str(n)} for v, n in f.choices(event)],
        }
        for f in FIELDS.values()
    ]


def clean(event, criteria) -> dict:
    """``criteria`` in a canonical form, or ``BrokenFilter``."""
    if not isinstance(criteria, dict):
        raise BrokenFilter(_("The filter is not valid."))
    unknown = set(criteria) - set(FIELDS)
    if unknown:
        raise BrokenFilter(_("The filter uses something that no longer exists."))
    cleaned = {}
    for key, f in FIELDS.items():
        if key not in criteria:
            continue
        values = criteria[key]
        allowed = [value for value, _label in f.choices(event)]
        if (
            not isinstance(values, list)
            or not values
            or any(not isinstance(v, str) or v not in allowed for v in values)
        ):
            raise BrokenFilter(
                _("%(field)s: a choice in the filter no longer exists.")
                % {"field": f.label}
            )
        cleaned[key] = [value for value in allowed if value in values]
    return cleaned


def _either(names) -> str:
    names = [str(name) for name in names]
    if len(names) < 2:
        return "".join(names)
    return _("%(first)s or %(last)s") % {
        "first": ", ".join(names[:-1]),
        "last": names[-1],
    }


def sentence(event, criteria) -> str:
    """The filter in words, in the active language."""
    criteria = clean(event, criteria)
    text = _("Everyone at %(event)s") % {"event": event.name}
    phrases = [FIELDS[key].clause(event, values) for key, values in criteria.items()]
    if phrases:
        text = _("%(everyone)s who %(conditions)s") % {
            "everyone": text,
            "conditions": _(", and who ").join(phrases),
        }
    return text


def short_name(event, criteria) -> str:
    """The chosen labels, as a name for a filter nobody has named."""
    names = []
    for key, values in clean(event, criteria).items():
        labels = dict(FIELDS[key].choices(event))
        names.append(_either(labels[v] for v in values))
    return ", ".join(names)


def _holdings(event) -> list[Holding]:
    registrations = {
        r.pk: r
        for r in Registration.objects.filter(event=event).annotate(
            **{Payment.BALANCE_ANNOTATION: Payment.balance_subquery()}
        )
    }
    # An extra bought for one person, or for the whole registration (None).
    extras = defaultdict(set)
    for registration_id, attendee_id, extra_id in RegistrationExtra.objects.filter(
        registration__event=event
    ).values_list("registration_id", "attendee_id", "extra_id"):
        extras[registration_id, attendee_id].add(str(extra_id))
    checked_in = defaultdict(set)
    for attendee_id, session_id in CheckInRecord.objects.filter(
        session__event=event
    ).values_list("attendee_id", "session_id"):
        checked_in[attendee_id].add(str(session_id))

    def holding(ticket, session_id=None):
        return Holding(
            attendee_id=ticket.attendee_id,
            family_id=ticket.attendee.family_id,
            registration=registrations.get(ticket.registration_id),
            ticket_type=ticket.ticket_type_id and str(ticket.ticket_type_id),
            session=session_id and str(session_id),
            extras=frozenset(
                extras[ticket.registration_id, ticket.attendee_id]
                | extras[ticket.registration_id, None]
            ),
            checked_in=frozenset(checked_in[ticket.attendee_id]),
        )

    def tickets(model, **where):
        return (
            model.objects.filter(
                attendee__family__anonymized_at__isnull=True,
                attendee__anonymized_at__isnull=True,
                **where,
            )
            .select_related("attendee")
            .only(
                "attendee_id",
                "registration_id",
                "ticket_type_id",
                "attendee__family_id",
                *(["session_id"] if model is SessionTicket else []),
            )
        )

    return [holding(t) for t in tickets(EventTicket, event=event)] + [
        holding(t, t.session_id) for t in tickets(SessionTicket, session__event=event)
    ]


def count_people(event, filters) -> list[int]:
    """How many people each of several filters matches."""
    holdings = _holdings(event)
    return [
        len({h.attendee_id for h in people(event, criteria, holdings)})
        for criteria in filters
    ]


def people(event, criteria, holdings=None) -> list[Holding]:
    """The tickets the filter matches.

    Never one whose registration has an unconfirmed address: anybody can type
    somebody else's. Cancelled ones only when the filter asks for them.
    """
    criteria = clean(event, criteria)
    wants_cancelled = S.CANCELLED in criteria.get("status", ())
    return [
        h
        for h in (_holdings(event) if holdings is None else holdings)
        if h.status != S.PENDING_VERIFICATION
        and (wants_cancelled or h.status != S.CANCELLED)
        and all(FIELDS[key].test(h, v, criteria) for key, v in criteria.items())
    ]


@dataclass
class Recipient:
    family_id: object
    name: str
    email: str
    family_name: str
    attendee_ids: set = field(default_factory=set)
    opted_out: bool = False


def _usable(email) -> str:
    email = (email or "").strip()
    return "" if email.lower().endswith(".invalid") else email


def recipients(event, holdings) -> list[Recipient]:
    """One per address, plus one without an address per family that has none.

    A family that registered itself is reached at the address it gave. One that
    did not is reached through its first parent with an address.
    """
    by_family = defaultdict(list)
    for h in holdings:
        by_family[h.family_id].append(h)
    families = Family.objects.in_bulk(by_family)
    parents = defaultdict(list)
    for parent in (
        Parent.objects.filter(family__in=by_family)
        .defer("allergies", "notes")
        .order_by("first_name", "pk")
    ):
        parents[parent.family_id].append(parent)
    registered = defaultdict(list)
    for registration in (
        Registration.objects.filter(event=event, family__in=by_family)
        .exclude(status__in=[S.PENDING_VERIFICATION, S.CANCELLED])
        .order_by("submitted_at")
    ):
        registered[registration.family_id].append(registration)

    found: dict[str, Recipient] = {}
    for family_id in sorted(
        by_family, key=lambda pk: (families[pk].last_name or "", str(pk))
    ):
        matched = {
            h.registration.pk: h.registration
            for h in by_family[family_id]
            if h.registration
        }
        adults = parents[family_id]
        contacts = [
            email
            for registration in (list(matched.values()) or registered[family_id])
            if (email := _usable(registration.contact_email))
        ] or [_usable(p.email) for p in adults if _usable(p.email)][:1]
        attendees = {h.attendee_id for h in by_family[family_id]}
        for email in contacts or [""]:
            adult = next(
                (
                    p
                    for p in adults
                    if _usable(p.email).lower() == email.lower() and email
                ),
                adults[0] if adults else None,
            )
            name = (adult.first_name if adult else "") or families[family_id].last_name
            entry = found.setdefault(
                email.lower() or f"family:{family_id}",
                Recipient(
                    family_id,
                    name or "",
                    email,
                    families[family_id].last_name or "",
                ),
            )
            entry.attendee_ids |= attendees
    unwanted = opted_out(r.email for r in found.values())
    for r in found.values():
        r.opted_out = r.email in unwanted
    return list(found.values())


@dataclass(frozen=True)
class Audience:
    people: int
    reachable: list
    unreachable: list

    @property
    def token(self) -> str:
        """Changes when an address is added or removed, so that a send can be
        refused if the audience is no longer the one staff approved."""
        addresses = sorted(r.email.lower() for r in self.reachable)
        return hashlib.sha256("\n".join(addresses).encode()).hexdigest()


def _invited(event) -> Audience:
    """Everyone who agreed to invitations and is not already coming."""
    coming = {
        email.lower()
        for email in Registration.objects.filter(event=event)
        .exclude(status__in=[S.PENDING_VERIFICATION, S.CANCELLED])
        .values_list("contact_email", flat=True)
    }
    found = [
        Recipient(None, consent.name, consent.email, "")
        for consent in invitations.valid().order_by("name", "pk")
        if consent.email.lower() not in coming
    ]
    return Audience(people=len(found), reachable=found, unreachable=[])


def invitation_sentence(event) -> str:
    return _(
        "Everyone who has agreed to get invitations and is not registered for %(event)s"
    ) % {"event": event.name}


def audience(event: Event, criteria, kind=Mailout.Kind.INFORMATION) -> Audience:
    if kind == Mailout.Kind.INVITATION:
        return _invited(event)
    holdings = people(event, criteria)
    found = recipients(event, holdings)
    return Audience(
        people=len({h.attendee_id for h in holdings}),
        reachable=[r for r in found if r.email and not r.opted_out],
        unreachable=[r for r in found if not r.email or r.opted_out],
    )
