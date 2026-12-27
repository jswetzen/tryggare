"""Sending mailouts: one text to many people, through a server that allows it.

Kept apart from providers.py, which carries the mail somebody is waiting for.
Mailouts may use their own provider, always have their own send limit, and are
refused outright unless the provider is marked as allowing bulk mail. Everything sent as a mailout counts as bulk, however few the recipients.
"""

import logging
import smtplib
from datetime import timedelta
from math import ceil

from django.conf import settings
from django.core.mail import EmailMessage
from django.db.models import Max
from django.utils import timezone

from .models import EmailSendLog, MailProvider

logger = logging.getLogger(__name__)

NOT_CONFIGURED = "not_configured"
BULK_NOT_ALLOWED = "bulk_not_allowed"
NO_POSTAL_ADDRESS = "no_postal_address"
PAUSED = "paused"


# Why a mailout that has been started stands still for now.
LIMIT = "limit"
SERVER = "server"
SENDER_REFUSED = "sender_refused"


class NotSentYet(Exception):
    """Certainly not delivered, and nobody else's mail will be either for now.
    ``code`` says why, to staff."""

    def __init__(self, message, code=SERVER):
        super().__init__(message)
        self.code = code


class RecipientLater(Exception):
    """Certainly not delivered. This address may work later, others now."""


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


def _recently_sent() -> int:
    since = timezone.now() - timedelta(hours=settings.MAILOUT_SEND_LIMIT_WINDOW_HOURS)
    return EmailSendLog.objects.filter(
        channel=EmailSendLog.Channel.MAILOUT, sent_at__gte=since
    ).count()


def within_limit() -> bool:
    return _recently_sent() < settings.MAILOUT_SEND_LIMIT_MAX


def hours_to_send(mails: int) -> int:
    """About how long the limit makes so many mails take. 0 if they fit now."""
    limit = settings.MAILOUT_SEND_LIMIT_MAX
    if settings.DEMO_MODE or limit < 1:
        return 0
    over = _recently_sent() + mails - limit
    return max(0, ceil(over / limit)) * settings.MAILOUT_SEND_LIMIT_WINDOW_HOURS


def last_sent_at():
    return EmailSendLog.objects.filter(channel=EmailSendLog.Channel.MAILOUT).aggregate(
        last=Max("sent_at")
    )["last"]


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
            raise NotSentYet("mailouts are not allowed", code="")
        if settings.DEMO_MODE:
            # Unlike the registration mail's NullProvider, no text or address in
            # the log: there is no link in it that a demo visitor needs.
            logger.info("DEMO_MODE: mailout mail not sent")
            return
        if not within_limit():
            raise NotSentYet("the mailout limit is reached", code=LIMIT)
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
            code = codes[0] if codes else 550
            if 400 <= code < 500 and code != 421:  # 421: the server is closing.
                raise RecipientLater(f"server answered {code}") from exc
            self._raise_for(code, exc)
        except smtplib.SMTPSenderRefused as exc:
            # Our sender or account, so no other address would do better.
            self.close()
            raise NotSentYet(
                f"sender refused, server answered {exc.smtp_code}",
                code=SERVER if 400 <= exc.smtp_code < 500 else SENDER_REFUSED,
            ) from exc
        except smtplib.SMTPResponseException as exc:
            self.close()
            # Refused after the text, as greylisting and content filters may do.
            # It can be about this one mail, so the others must not wait for it.
            if isinstance(exc, smtplib.SMTPDataError) and (
                400 <= exc.smtp_code < 500 and exc.smtp_code != 421
            ):
                raise RecipientLater(f"server answered {exc.smtp_code}") from exc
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
