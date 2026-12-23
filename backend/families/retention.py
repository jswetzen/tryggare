"""When a family's data may be anonymised, shared by the daily retention run
(``anonymize_expired_data``) and the one-off ``rescrub_anonymized_families``."""

from django.db.models import Q
from django.utils import timezone

OPEN_CHECKIN = "open_checkin"
UPCOMING_TICKET = "upcoming_ticket"
LIVE_REGISTRATION = "live_registration"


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
