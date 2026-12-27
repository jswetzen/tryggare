"""
Thin transactional-send entrypoint. See providers.py for the hard
constraints on what belongs in a message body and what this path may be
used for.
"""

import logging

from . import testmode
from .providers import get_provider

logger = logging.getLogger(__name__)


def send_transactional_email(to: str, subject: str, body: str) -> bool:
    """True only when the provider accepted the message (see
    NotificationProvider.send). Callers must not report a mail as sent on
    anything else.

    Also True when test mode captured it: the mail is dealt with, and must not
    be tried again. The pages say that test mode is on (MailTestNotice.svelte).
    """
    if not to or to.lower().endswith(".invalid"):
        # The placeholder address of an anonymised person (families/dsar.py).
        logger.warning("Refusing to send %r to a placeholder address", subject)
        return False
    if testmode.captures(to):
        testmode.capture(to, subject, body)
        return True
    return bool(get_provider().send(to, subject, body))
