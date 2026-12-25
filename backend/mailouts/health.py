"""Pauses mailouts before bounces or complaints cost the sender its account.

Lettermint closes accounts above 10 % hard bounces or 0.1 % spam complaints
(https://lettermint.co/acceptable-use). Mailouts stop at half of that and stay
stopped until a superuser starts them again in Django admin.

With fewer than 2000 mails in the period one complaint is enough. That is on
purpose: it is far above the limit, and somebody should look at why.
"""

import logging
from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from notifications.bulk import bulk_provider
from notifications.models import MailProvider

from .models import MailoutRecipient

logger = logging.getLogger(__name__)

PERIOD = timedelta(days=30)
MAX_BOUNCED = 0.05
# One or two misspelled addresses in a small mailout prove nothing.
MIN_BOUNCES = 3
MAX_COMPLAINTS = 0.0005

R = MailoutRecipient.Status


def check() -> None:
    provider = bulk_provider()
    if provider is None or provider.mailouts_paused:
        return
    since = timezone.now() - PERIOD
    if provider.resumed_at:
        since = max(since, provider.resumed_at)
    bounced = Q(reason=MailoutRecipient.Reason.BOUNCED)
    counts = MailoutRecipient.objects.filter(attempted_at__gte=since).aggregate(
        accepted=Count("pk", filter=Q(status=R.SENT) | Q(complained=True) | bounced),
        bounced=Count("pk", filter=bounced),
        complained=Count("pk", filter=Q(complained=True)),
    )
    accepted = counts["accepted"]
    if counts["complained"] > accepted * MAX_COMPLAINTS:
        reason = MailProvider.PauseReason.COMPLAINTS
    elif (
        counts["bounced"] >= MIN_BOUNCES and counts["bounced"] > accepted * MAX_BOUNCED
    ):
        reason = MailProvider.PauseReason.BOUNCES
    else:
        return
    MailProvider.objects.filter(pk=provider.pk, mailouts_paused=False).update(
        mailouts_paused=True, pause_reason=reason
    )
    logger.error("Mailouts paused (%s): %s", reason, counts)
