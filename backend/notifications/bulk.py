"""Sending mailouts: one text to many people, through a server that allows it.

Kept apart from providers.py, which carries the mail somebody is waiting for.
Mailouts may use their own server (MAILOUT_EMAIL_*), always have their own send
limit, and are refused outright unless the server is declared to allow bulk
mail. Everything sent as a mailout counts as bulk, however few the recipients.
"""

import logging
import smtplib
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.utils import timezone

from .models import EmailSendLog

logger = logging.getLogger(__name__)

# Their terms forbid bulk mail, so the setting cannot switch it on by mistake.
FORBIDDEN_HOSTS = ("simply.com",)

NOT_CONFIGURED = "not_configured"
BULK_NOT_ALLOWED = "bulk_not_allowed"


class NotSentYet(Exception):
    """Certainly not delivered, and worth another try later."""


class Refused(Exception):
    """Certainly not delivered, and trying again will not help."""


class OutcomeUnknown(Exception):
    """The connection broke mid-message: it may have been delivered."""


@dataclass(frozen=True)
class BulkServer:
    host: str
    port: int
    username: str
    password: str
    use_tls: bool
    sender: str
    allows_bulk: bool
    lettermint_route: str = ""


def bulk_server() -> BulkServer:
    """Lettermint if it is set up, else the mailouts' own server, else the
    deployment's own."""
    if settings.LETTERMINT_TOKEN:
        return BulkServer(
            host="smtp.lettermint.co",
            port=587,
            username="lettermint",
            password=settings.LETTERMINT_TOKEN,
            use_tls=True,
            sender=settings.MAILOUT_FROM_EMAIL or settings.DEFAULT_FROM_EMAIL,
            allows_bulk=True,
            lettermint_route=settings.LETTERMINT_ROUTE,
        )
    if settings.MAILOUT_EMAIL_HOST:
        return BulkServer(
            host=settings.MAILOUT_EMAIL_HOST,
            port=settings.MAILOUT_EMAIL_PORT,
            username=settings.MAILOUT_EMAIL_HOST_USER,
            password=settings.MAILOUT_EMAIL_HOST_PASSWORD,
            use_tls=settings.MAILOUT_EMAIL_USE_TLS,
            sender=settings.MAILOUT_FROM_EMAIL or settings.DEFAULT_FROM_EMAIL,
            allows_bulk=settings.MAILOUT_EMAIL_ALLOWS_BULK,
        )
    return BulkServer(
        host=settings.EMAIL_HOST,
        port=settings.EMAIL_PORT,
        username=settings.EMAIL_HOST_USER,
        password=settings.EMAIL_HOST_PASSWORD,
        use_tls=settings.EMAIL_USE_TLS,
        sender=settings.DEFAULT_FROM_EMAIL,
        allows_bulk=settings.EMAIL_ALLOWS_BULK,
    )


def blocked_reason() -> str | None:
    """Why no mailout can be sent from this deployment, or None."""
    if settings.DEMO_MODE:
        return None
    server = bulk_server()
    if not server.host:
        return NOT_CONFIGURED
    host = server.host.lower().rstrip(".")
    if not server.allows_bulk or any(
        host == name or host.endswith(f".{name}") for name in FORBIDDEN_HOSTS
    ):
        return BULK_NOT_ALLOWED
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
        self.server = bulk_server()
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
            connection = get_connection(
                host=self.server.host,
                port=self.server.port,
                username=self.server.username,
                password=self.server.password,
                use_tls=self.server.use_tls,
                timeout=settings.EMAIL_TIMEOUT,
            )
            connection.open()
            self.connection = connection
        return self.connection

    def _headers(self, unsubscribe: str, reference: str) -> dict:
        headers = {
            # One click in the mail program itself (RFC 8058).
            "List-Unsubscribe": f"<{unsubscribe}>",
            "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        }
        if self.server.lettermint_route:
            headers["X-Lettermint-Route"] = self.server.lettermint_route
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
            from_email=self.server.sender or None,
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
