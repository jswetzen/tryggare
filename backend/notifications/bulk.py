"""Sending mailouts: one text to many people, through a server that allows it.

Kept apart from providers.py, which carries the mail somebody is waiting for.
Mailouts may use their own provider, always have their own send limit, and are
refused outright unless the provider is marked as allowing bulk mail. Everything sent as a mailout counts as bulk, however few the recipients.
"""

import logging
import smtplib
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage
from django.utils import timezone

from .models import EmailSendLog, MailProvider

logger = logging.getLogger(__name__)

NOT_CONFIGURED = "not_configured"
BULK_NOT_ALLOWED = "bulk_not_allowed"
NO_POSTAL_ADDRESS = "no_postal_address"
PAUSED = "paused"


class NotSentYet(Exception):
    """Certainly not delivered, and worth another try later."""


class Refused(Exception):
    """Certainly not delivered, and trying again will not help."""


class OutcomeUnknown(Exception):
    """The connection broke mid-message: it may have been delivered."""


def bulk_provider() -> MailProvider | None:
    return MailProvider.objects.filter(for_mailouts=True).first()


def blocked_reason() -> str | None:
    """Why no mailout can be sent from this deployment, or None."""
    if settings.DEMO_MODE:
        return None
    provider = bulk_provider()
    if provider is None:
        return NOT_CONFIGURED
    if not provider.allows_bulk or provider.forbids_bulk:
        return BULK_NOT_ALLOWED
    if not provider.postal_address.strip():
        return NO_POSTAL_ADDRESS
    if provider.mailouts_paused:
        return PAUSED
    return None


def within_limit() -> bool:
    since = timezone.now() - timedelta(hours=settings.MAILOUT_SEND_LIMIT_WINDOW_HOURS)
    sent = EmailSendLog.objects.filter(
        channel=EmailSendLog.Channel.MAILOUT, sent_at__gte=since
    ).count()
    return sent < settings.MAILOUT_SEND_LIMIT_MAX


class BulkSender:
    """One connection, reused for a run of mails. Use as a context manager."""

    def __init__(self):
        self.provider = bulk_provider()
        self.connection = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        connection, self.connection = self.connection, None
        if connection is not None:
            try:
                connection.close()
            except Exception:
                logger.warning("Could not close the mailout connection", exc_info=True)

    def _open(self):
        if self.connection is None:
            connection = self.provider.connection()
            connection.open()
            self.connection = connection
        return self.connection

    def _headers(self, unsubscribe: str, reference: str) -> dict:
        headers = {
            # One click in the mail program itself (RFC 8058).
            "List-Unsubscribe": f"<{unsubscribe}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
        if self.provider.kind == MailProvider.Kind.LETTERMINT:
            if self.provider.bulk_route:
                headers["X-Lettermint-Route"] = self.provider.bulk_route
            if reference:
                headers["X-LM-Metadata-recipient"] = reference
        return headers

    def send(
        self,
        to: str,
        subject: str,
        body: str,
        *,
        unsubscribe: str,
        reference: str = "",
    ) -> None:
        """Returns when the server has accepted the mail; otherwise raises one
        of the three exceptions above. ``reference`` comes back in Lettermint's
        reports about the mail."""
        if blocked_reason():
            raise NotSentYet("mailouts are not allowed")
        if settings.DEMO_MODE:
            # Unlike the registration mail's NullProvider, no text or address in
            # the log: there is no link in it that a demo visitor needs.
            logger.info("DEMO_MODE: mailout mail not sent")
            return
        if not within_limit():
            raise NotSentYet("the mailout limit is reached")
        try:
            connection = self._open()
        except Exception as exc:
            self.close()
            raise NotSentYet("no connection to the mail server") from exc
        message = EmailMessage(
            subject=subject,
            body=body,
            from_email=self.provider.sender or None,
            to=[to],
            headers=self._headers(unsubscribe, reference),
            connection=connection,
        )
        try:
            message.send()
        except smtplib.SMTPRecipientsRefused as exc:
            self.close()
            codes = [code for code, _text in exc.recipients.values()]
            self._raise_for(codes[0] if codes else 550, exc)
        except smtplib.SMTPResponseException as exc:
            self.close()
            self._raise_for(exc.smtp_code, exc)
        except ValueError as exc:  # An address or header Python will not send.
            raise Refused("invalid message") from exc
        except Exception as exc:
            self.close()
            raise OutcomeUnknown("connection lost") from exc
        EmailSendLog.objects.create(channel=EmailSendLog.Channel.MAILOUT)

    @staticmethod
    def _raise_for(code, exc):
        if 400 <= code < 500:
            raise NotSentYet(f"server answered {code}") from exc
        raise Refused(f"server answered {code}") from exc
