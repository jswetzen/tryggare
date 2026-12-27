"""Test mode: mail goes only to the addresses on a list, and the rest is kept
in Django admin instead of being sent.

For trying out an installation before its families use it. The demo is always
in test mode, with nobody on the list. Every way out asks ``captures`` first:
registration mail (emails.py), mailouts (bulk.py) and the provider's test.
"""

from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .models import CapturedMail, MailTestMode

# It holds names, addresses and links that work.
KEPT = timedelta(days=7)


def is_on() -> bool:
    return settings.DEMO_MODE or MailTestMode.objects.filter(enabled=True).exists()


def addresses() -> set[str]:
    """Who gets real mail while test mode is on."""
    if settings.DEMO_MODE:
        return set()
    row = MailTestMode.objects.first()
    return set(row.listed()) if row else set()


def captures(to: str) -> bool:
    """Whether a mail to this address must not be sent."""
    return is_on() and to.strip().lower() not in addresses()


def capture(to: str, subject: str, body: str, *, mailout: bool = False) -> None:
    CapturedMail.objects.create(to=to, subject=subject, body=body, mailout=mailout)


def forget(emails) -> None:
    """Erasure."""
    for email in emails:
        CapturedMail.objects.filter(to__iexact=email).delete()


def purge() -> None:
    CapturedMail.objects.filter(captured_at__lt=timezone.now() - KEPT).delete()
