"""
Thin transactional-send entrypoint. See providers.py for the hard
constraints on what belongs in a message body and what this path may be
used for.
"""

from .providers import get_provider


def send_transactional_email(to: str, subject: str, body: str) -> bool:
    """True only when the provider accepted the message (see
    NotificationProvider.send). Callers must not report a mail as sent on
    anything else."""
    return bool(get_provider().send(to, subject, body))
