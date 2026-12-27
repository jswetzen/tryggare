"""Agreeing to invitations without registering for an event.

The person types an address and gets a link to confirm it. Everything is in
that link, so nothing is stored about an address nobody has confirmed. It is in
the part after #, which browsers never send, so it ends up in no server log.
"""

from datetime import datetime
from datetime import timezone as dt_timezone
from datetime import timedelta
import logging

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.utils import timezone
from django.utils.translation import get_language
from django.utils.translation import gettext as _

from notifications.emails import send_transactional_email
from notifications.providers import can_send_in_bulk

from . import invitations, optout
from .models import InvitationConsent

logger = logging.getLogger(__name__)

LINK_LASTS = timedelta(hours=48)
# Anybody can type somebody else's address.
MAILS_PER_ADDRESS = 3
PER = timedelta(days=1)
_SALT = "mailouts.signup"


def page() -> str:
    return f"{settings.FRONTEND_BASE_URL}/invitations"


def ask_to_confirm(*, name: str, email: str) -> bool:
    """False if the mail could not be sent. An address that has had its mails
    for today counts as sent, or the answer would tell a stranger about it."""
    key = f"invitation-signup:{optout.hash_address(email)}"
    if cache.get(key, 0) >= MAILS_PER_ADDRESS:
        return True
    # Mail about registrations goes first.
    if not can_send_in_bulk():
        return False
    token = signing.dumps(
        {"name": name, "email": email, "at": timezone.now().timestamp()}, salt=_SALT
    )
    sender = settings.DATA_CONTROLLER_NAME
    subject = _("Confirm that you want invitations")
    body = _(
        "Somebody, hopefully you, asked for invitations to future events "
        "to be sent to this address%(sender)s. "
        "Confirm by visiting the link below:\n"
        "%(url)s\n\n"
        "The link works for 48 hours. If it was not you, you can ignore this email."
    ) % {
        "sender": _(" from %(name)s") % {"name": sender} if sender else "",
        "url": f"{page()}#{token}",
    }
    try:
        sent = send_transactional_email(to=email, subject=subject, body=body)
    except Exception:
        logger.exception("Could not send a confirmation of invitations")
        return False
    if sent:
        cache.add(key, 0, PER.total_seconds())
        cache.incr(key)
    return sent


def confirm(token: str) -> bool:
    """Saves the consent. The wording kept is the one next to the button that
    was just pressed."""
    try:
        asked = signing.loads(token, salt=_SALT, max_age=LINK_LASTS)
    except signing.BadSignature:
        return False
    invitations.save(
        asked["email"],
        source=InvitationConsent.Source.WEBSITE,
        name=asked["name"],
        event=None,
        event_name="",
        wording=invitations.wording(get_language() or "sv", website=True),
        consented_at=datetime.fromtimestamp(asked["at"], dt_timezone.utc),
        confirmed_at=timezone.now(),
    )
    return True
