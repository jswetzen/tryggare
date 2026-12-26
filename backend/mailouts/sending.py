"""Starting, running and stopping a mailout.

A mail is claimed in the database before it is handed to the server, so a run
that dies half-way continues with the ones not yet claimed and never mails
anyone twice. The one it died on is reported as unknown rather than tried again.
"""

import logging
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from notifications.bulk import (
    BulkSender,
    Captured,
    NotSentYet,
    OutcomeUnknown,
    Refused,
    blocked_reason,
    bulk_provider,
)

from . import optout
from .audience import audience
from .models import Mailout, MailoutRecipient
from .text import fill_in, footer, one_line

logger = logging.getLogger(__name__)

R = MailoutRecipient.Status
Reason = MailoutRecipient.Reason

# A mail that says "tomorrow" is worse late than never.
GIVE_UP_AFTER = timedelta(hours=24)
# Long enough for thanks and lost property. After that a mail to last time's
# participants is an invitation, and needs their consent.
INFORMATION_UNTIL = timedelta(days=30)
# Far longer than one mail can take (EMAIL_TIMEOUT).
CLAIM_IS_STALE_AFTER = timedelta(minutes=10)


class CannotSend(Exception):
    """``code`` is one of the class constants or a bulk.blocked_reason."""

    NOT_A_DRAFT = "not_a_draft"
    INCOMPLETE = "incomplete"
    AUDIENCE_CHANGED = "audience_changed"
    NOBODY = "nobody"
    EVENT_OVER = "event_over"

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def information_closed(event) -> bool:
    return timezone.localdate() > event.end_date + INFORMATION_UNTIL


def start(mailout_id, *, token, user) -> Mailout:
    """Fixes who gets the mail and hands it to the background job. ``token`` is
    the audience staff approved in the preview."""
    if reason := blocked_reason():
        raise CannotSend(reason)
    with transaction.atomic():
        mailout = Mailout.objects.select_for_update().get(pk=mailout_id)
        if mailout.status != Mailout.Status.DRAFT:
            raise CannotSend(CannotSend.NOT_A_DRAFT)
        if not mailout.subject.strip() or not mailout.body.strip():
            raise CannotSend(CannotSend.INCOMPLETE)
        if mailout.kind == Mailout.Kind.INFORMATION and information_closed(
            mailout.event
        ):
            raise CannotSend(CannotSend.EVENT_OVER)
        found = audience(mailout.event, mailout.criteria, mailout.kind)
        if found.token != token:
            raise CannotSend(CannotSend.AUDIENCE_CHANGED)
        if not found.reachable:
            raise CannotSend(CannotSend.NOBODY)
        MailoutRecipient.objects.bulk_create(
            MailoutRecipient(
                mailout=mailout,
                family_id=r.family_id,
                name=r.name,
                email=r.email,
                status=(
                    R.OPTED_OUT
                    if r.opted_out
                    else R.PENDING
                    if r.email
                    else R.NO_ADDRESS
                ),
            )
            for r in [*found.reachable, *found.unreachable]
        )
        mailout.status = Mailout.Status.SENDING
        mailout.sent_by = user
        mailout.queued_at = timezone.now()
        mailout.save(update_fields=["status", "sent_by", "queued_at"])
    return mailout


def stop(mailout_id) -> Mailout:
    """Stops what has not been sent yet. What has, has."""
    with transaction.atomic():
        mailout = Mailout.objects.select_for_update().get(pk=mailout_id)
        if mailout.status == Mailout.Status.SENDING:
            mailout.recipients.filter(status=R.PENDING).update(
                status=R.FAILED, reason=Reason.STOPPED
            )
            mailout.status = Mailout.Status.STOPPED
            mailout.finished_at = timezone.now()
            mailout.save(update_fields=["status", "finished_at"])
    return mailout


def run_mailouts() -> None:
    """The background job. Safe to run in two processes at once."""
    now = timezone.now()
    MailoutRecipient.objects.filter(
        status=R.SENDING, attempted_at__lt=now - CLAIM_IS_STALE_AFTER
    ).update(status=R.FAILED, reason=Reason.UNKNOWN)
    for mailout in (
        Mailout.objects.filter(status=Mailout.Status.SENDING)
        .select_related("event")
        .order_by("queued_at")
    ):
        try:
            _run(mailout, now)
        except Exception:
            # One bad mailout must not hold up the rest.
            logger.exception("Mailout %s failed", mailout.pk)


def _run(mailout, now) -> None:
    waiting = mailout.recipients.filter(status=R.PENDING)
    if mailout.queued_at < now - GIVE_UP_AFTER:
        waiting.update(status=R.FAILED, reason=Reason.EXPIRED)
    with BulkSender() as sender:
        for recipient in list(waiting):
            # Only one process, and only once, gets a 1 here. It is 0 too when
            # the mailout was stopped or the family erased since.
            if not MailoutRecipient.objects.filter(
                pk=recipient.pk, status=R.PENDING
            ).update(status=R.SENDING, attempted_at=timezone.now()):
                continue
            if optout.opted_out([recipient.email]):  # Since the mailout started.
                _record(recipient, {"status": R.OPTED_OUT})
                continue
            outcome = {"status": R.SENT}
            keep_going = True
            link = optout.link(recipient.email)
            try:
                sender.send(
                    recipient.email,
                    *filled_in(mailout, recipient.name, link),
                    unsubscribe=link,
                    reference=str(recipient.pk),
                )
            except Captured:
                outcome = {"status": R.CAPTURED}
            except NotSentYet as exc:
                logger.warning("Mailout %s waits: %s", mailout.pk, exc)
                outcome, keep_going = {"status": R.PENDING}, False
            except Refused as exc:
                logger.warning("Mailout %s, one mail refused: %s", mailout.pk, exc)
                outcome = {"status": R.FAILED, "reason": Reason.REFUSED}
            except OutcomeUnknown:
                logger.warning("Mailout %s, connection lost", mailout.pk)
                outcome = {"status": R.FAILED, "reason": Reason.UNKNOWN}
            _record(recipient, outcome)
            if not keep_going:
                break
    _finish(mailout)


def _record(recipient, outcome) -> None:
    """Under the mailout's lock, so that a mail put back to wait while staff
    press stop is not left waiting for ever."""
    with transaction.atomic():
        mailout = Mailout.objects.select_for_update().get(pk=recipient.mailout_id)
        if outcome["status"] == R.PENDING and mailout.status != Mailout.Status.SENDING:
            outcome = {"status": R.FAILED, "reason": Reason.STOPPED}
        MailoutRecipient.objects.filter(pk=recipient.pk, status=R.SENDING).update(
            **outcome
        )


def _finish(mailout) -> None:
    with transaction.atomic():
        locked = Mailout.objects.select_for_update().get(pk=mailout.pk)
        if (
            locked.status == Mailout.Status.SENDING
            and not locked.recipients.filter(status__in=[R.PENDING, R.SENDING]).exists()
        ):
            locked.status = Mailout.Status.SENT
            locked.finished_at = timezone.now()
            locked.save(update_fields=["status", "finished_at"])


def filled_in(mailout, name, unsubscribe) -> tuple[str, str]:
    """Subject and text as one recipient gets them."""
    subject, body = (
        fill_in(text, mailout.event, name=name, language=mailout.language)
        for text in (mailout.subject, mailout.body)
    )
    provider = bulk_provider()
    return one_line(subject), body + footer(
        mailout.event,
        unsubscribe,
        mailout.language,
        invitation=mailout.kind == Mailout.Kind.INVITATION,
        address=provider.postal_address if provider else "",
    )
