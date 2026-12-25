"""What Lettermint reports about mail it has accepted.

https://lettermint.co/docs/platform/webhooks/signing and .../webhooks/events.
Every change here can be made twice, so a report sent again does no harm.
"""

import hashlib
import hmac
import logging
import re
import time
from uuid import UUID

from django.db.models import Q

from notifications.models import MailProvider
from notifications.secrets import SecretUnreadable

from . import health, optout
from .models import MailoutRecipient

logger = logging.getLogger(__name__)

TOLERANCE_SECONDS = 300
_SIGNATURE = re.compile(r"t=(\d{1,12}),v1=([0-9a-f]{64})")

R = MailoutRecipient.Status
Reason = MailoutRecipient.Reason

NOT_DELIVERED = {"message.hard_bounced", "message.failed", "message.suppressed"}
WANTS_NO_MORE = {"message.unsubscribed", "message.spam_complaint"}


def webhook_secrets() -> list[str]:
    secrets = []
    for provider in MailProvider.objects.filter(
        kind=MailProvider.Kind.LETTERMINT, webhook_secret_encrypted__isnull=False
    ):
        try:
            secrets.append(provider.webhook_secret())
        except SecretUnreadable:
            logger.error("%s: the webhook secret cannot be read", provider)
    return secrets


def is_genuine(body: bytes, signature: str, secret: str) -> bool:
    match = _SIGNATURE.fullmatch(signature.replace(" ", ""))
    if not match or abs(time.time() - int(match[1])) > TOLERANCE_SECONDS:
        return False
    expected = hmac.new(
        secret.encode(), match[1].encode() + b"." + body, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, match[2])


def handle(payload: dict) -> None:
    event, data = payload.get("event"), payload.get("data")
    if not isinstance(data, dict):
        return
    address = data.get("recipient")
    if event in WANTS_NO_MORE and isinstance(address, str):
        optout.opt_out(address)
        if event == "message.spam_complaint":
            _update(data, complained=True)
    elif event in NOT_DELIVERED:
        reasons = [data.get("reason"), *(data.get("matching_reasons") or [])]
        if event == "message.suppressed" and "unsubscribe" in reasons:
            if isinstance(address, str):
                optout.opt_out(address)
            _update(data, status=R.OPTED_OUT, reason="")
        else:
            _update(data, status=R.FAILED, reason=Reason.BOUNCED)
    health.check()


def _update(data, **outcome) -> None:
    """The recipient is found by the reference bulk.py sent along. Test mails
    have none. The report can arrive before the send itself is recorded."""
    metadata = data.get("metadata")
    try:
        reference = UUID(str(metadata["recipient"]))
    except (KeyError, TypeError, ValueError):
        return
    MailoutRecipient.objects.filter(
        Q(status__in=[R.SENDING, R.SENT]) | Q(reason=Reason.UNKNOWN), pk=reference
    ).update(**outcome)
