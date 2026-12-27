"""
Pluggable transactional-email sending.

Two hard constraints, both surfaced while wiring this up for Simply.com's
SMTP relay (the first real provider):

- Never put allergy/health text (or any Art. 9 data) in an email body —
  once sent, it lives in the guardian's inbox and the provider's own logs
  indefinitely, outside this app's retention/anonymization pipeline.
- This path is for transactional mail only (confirmations, receipts,
  consent-renewal notices). Simply's terms of service prohibit
  newsletters/bulk mail through smtp.simply.com and cap volume around
  300 messages/4h — mailouts go through bulk.py, and only through a provider
  marked as allowing it.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Protocol

from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

logger = logging.getLogger(__name__)


class NotificationProvider(Protocol):
    def send(self, to: str, subject: str, body: str) -> bool:
        """True only when the message was handed over for delivery. False means
        it was dropped; a transport error raises."""
        ...


def _recent_sends() -> int:
    from .models import EmailSendLog

    window_start = timezone.now() - timedelta(
        hours=settings.EMAIL_SEND_BUDGET_WINDOW_HOURS
    )
    return EmailSendLog.objects.filter(
        channel=EmailSendLog.Channel.REGISTRATION, sent_at__gte=window_start
    ).count()


def can_send_in_bulk() -> bool:
    """Whether a scheduled batch may send its next mail. A quarter of the
    budget is left for mail someone is waiting for, such as a verification
    link. False when email is not configured at all."""
    if isinstance(get_provider(), DisabledProvider):
        return False
    return _recent_sends() < settings.EMAIL_SEND_BUDGET_MAX * 3 // 4


class SmtpProvider:
    """Sends through one MailProvider row, over SMTP."""

    def __init__(self, provider):
        self.provider = provider

    def send(self, to: str, subject: str, body: str) -> bool:
        from .models import EmailSendLog

        recent_sends = _recent_sends()
        if recent_sends >= settings.EMAIL_SEND_BUDGET_MAX:
            # Refuse rather than raise: a burst (e.g. a registration spam wave)
            # must not take down the shared channel for everything else that
            # sends through it, and the caller (a request handler) shouldn't
            # 500 just because the mailbox side of a feature is degraded.
            logger.error(
                "Send-budget circuit breaker tripped (%d sends in the last %dh); "
                "refusing to send to %s",
                recent_sends,
                settings.EMAIL_SEND_BUDGET_WINDOW_HOURS,
                to,
            )
            return False

        if address := self.provider.postal_address.strip():
            body = f"{body.rstrip()}\n\n--\n{address}\n"
        send_mail(
            subject=subject,
            message=body,
            from_email=self.provider.sender or None,
            recipient_list=[to],
            connection=self.provider.connection(),
        )
        EmailSendLog.objects.create()
        return True


class NullProvider:
    """No-op provider for DEMO_MODE — logging the full body is deliberate.

    Reports success: the demo simulates delivery, so its flows read as they
    would on a real deployment.

    DEMO_MODE is a supported, *deliberate* no-email deployment state (the
    public demo instance). Logging the body (not just the recipient) here is
    intentional: it's the only way to recover a verification link on that
    instance, since no real inbox exists to check. Do not reuse this class
    for "email just isn't configured" — that's a different state with
    different (much stricter) logging requirements; see DisabledProvider.
    """

    def send(self, to: str, subject: str, body: str) -> bool:
        logger.warning(
            "DEMO_MODE: email sending disabled; skipping send to %s\nSubject: %s\n%s",
            to,
            subject,
            body,
        )
        return True


class DisabledProvider:
    """No-op provider for an *unconfigured* (non-demo) deployment.

    This is the production-safety fallback: DEMO_MODE is off but no
    MailProvider carries registration mail. Unlike NullProvider, this must never log the body —
    it may contain a verification/payment link with a live, unguessable
    token, and logs are not a place that data belongs. We log only enough
    for an operator to notice and diagnose the drop: recipient and subject,
    at error level so it's loud.
    """

    def send(self, to: str, subject: str, body: str) -> bool:
        logger.error(
            "No mail provider is used for registration mail; dropping message "
            "instead of sending it. To: %s Subject: %s Add one in Django admin "
            "under Mail providers.",
            to,
            subject,
        )
        return False


def get_provider() -> NotificationProvider:
    """What carries registration mail right now. Two distinct no-op states are
    kept apart: DEMO_MODE is deliberate and logs the full body (NullProvider);
    a deployment where none is chosen in Django admin does not
    (DisabledProvider)."""
    from .models import MailProvider

    if settings.DEMO_MODE:
        return NullProvider()
    provider = MailProvider.objects.filter(for_registrations=True).first()
    return SmtpProvider(provider) if provider else DisabledProvider()
