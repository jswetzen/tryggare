"""When a family's data may be anonymised, shared by the daily retention run
(``anonymize_expired_data``) and the one-off ``rescrub_anonymized_families``."""

from datetime import datetime, time

from django.db.models import Max, Q
from django.utils import timezone

OPEN_CHECKIN = "open_checkin"
UPCOMING_TICKET = "upcoming_ticket"
LIVE_REGISTRATION = "live_registration"
RECENT_ACTIVITY = "recent_activity"


def _not_ended(event_path: str, now) -> Q:
    """The event at ``event_path`` has not ended: by its own end date, or by a
    session scheduled past it."""
    return Q(**{f"{event_path}__end_date__gte": timezone.localdate(now)}) | Q(
        **{f"{event_path}__sessions__end_time__gte": now}
    )


def protected_by(family, *, now) -> str | None:
    """Why this family must not be anonymised however old it is, or None."""
    from checkins.models import CheckInRecord
    from events.models import EventTicket, SessionTicket, Ticket
    from registrations.models import Registration

    if CheckInRecord.objects.filter(
        attendee__family=family, check_out_time__isnull=True
    ).exists():
        return OPEN_CHECKIN

    mine = Q(attendee__family=family)
    if (
        EventTicket.objects.filter(mine & _not_ended("event", now)).exists()
        or SessionTicket.objects.filter(
            mine & _not_ended("session__event", now)
        ).exists()
        or Ticket.objects.filter(
            mine & (Q(session__isnull=True) | _not_ended("session__event", now))
        ).exists()
    ):
        return UPCOMING_TICKET

    if (
        family.registrations.exclude(status=Registration.Status.CANCELLED)
        .filter(_not_ended("event", now))
        .exists()
    ):
        return LIVE_REGISTRATION
    return None


def last_activity(family) -> datetime:
    """The latest sign of life: a check-in, an edited child, a submitted
    registration, or the end of an event the family had a ticket or a
    registration for. Without a check-in the family's creation counts too, so
    one added recently for a long past event is not taken for an old one."""
    from events.models import Event, Session

    theirs = (
        Q(event_tickets__attendee__family=family)
        | Q(sessions__session_tickets__attendee__family=family)
        | Q(sessions__tickets__attendee__family=family)
        | Q(registrations__family=family)
    )
    events = list(Event.objects.filter(theirs).values_list("pk", "end_date").distinct())
    dates = [
        family.last_participation_date,
        family.attendees.aggregate(d=Max("last_participation_date"))["d"],
        family.registrations.aggregate(d=Max("submitted_at"))["d"],
        Session.objects.filter(event__in=[pk for pk, _end in events]).aggregate(
            d=Max("end_time")
        )["d"],
        *(
            timezone.make_aware(datetime.combine(end_date, time.max))
            for _pk, end_date in events
        ),
    ]
    if family.last_participation_date is None:
        dates.append(family.created_at)
    return max(d for d in dates if d is not None)


def kept_because(family, *, cutoff, now) -> str | None:
    """Why retention must leave this family alone for now, or None."""
    reason = protected_by(family, now=now)
    if reason is None and last_activity(family) >= cutoff:
        reason = RECENT_ACTIVITY
    return reason
