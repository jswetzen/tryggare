"""Consent to be invited to future events: asked at registration and on the
sign-up page (signup.py), kept apart from the family so that it outlives the event's data, and the only thing an
invitation can be sent on.

The question is worded here, not in the frontend, so that what is stored as
proof is what the person read.
"""

from datetime import timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone, translation
from django.utils.translation import gettext as _

from notifications.bulk import bulk_provider

from . import optout
from .models import InvitationConsent, MailoutRecipient, OptOut

REDACTED = "REDACTED"
# A yes is not for ever. Registering again with the box ticked renews it.
CONSENT_LASTS = timedelta(days=3 * 365)
# How long a withdrawn consent, and who got which invitation, can be shown to
# somebody who complains.
PROOF_KEPT = timedelta(days=365)


def offered() -> bool:
    """Never ask for a consent this deployment has no way to use."""
    if settings.DEMO_MODE:
        return True
    provider = bulk_provider()
    return bool(provider and provider.allows_bulk and not provider.forbids_bulk)


def question(language: str, *, website: bool = False) -> dict:
    with translation.override(language):
        sender = settings.DATA_CONTROLLER_NAME
        return {
            "label": _("Email me invitations to future events from %(name)s")
            % {"name": sender}
            if sender
            else _("Email me invitations to the organizer's future events"),
            "help": _(
                "Your name and email address are kept for this. You can say no at "
                "any time with the link in every email."
            )
            if website
            else _(
                "Optional. Your name and email address are then kept after this "
                "event too. You can say no at any time with the link in every email."
            ),
        }


def wording(language: str, *, website: bool = False) -> str:
    asked = question(language, website=website)
    return f"{asked['label']}\n{asked['help']}"


def record(registration) -> None:
    """Called once the address is confirmed: anybody can type somebody else's."""
    if not registration.invitation_wording:
        return
    save(
        registration.contact_email,
        source=InvitationConsent.Source.REGISTRATION,
        name=_greeting(registration),
        event=registration.event,
        event_name=registration.event.name,
        wording=registration.invitation_wording,
        consented_at=registration.submitted_at,
        confirmed_at=registration.verified_at,
    )


def _greeting(registration) -> str:
    """The parent whose address it is, or all of them when nothing says who."""
    parents = list(registration.family.parents.order_by("first_name", "pk"))
    address = registration.contact_email.lower()
    own = [p for p in parents if (p.email or "").lower() == address]
    names = " & ".join(p.first_name for p in own[:1] or parents if p.first_name)
    return (names or registration.family.last_name or "")[:255]


def save(email: str, **proof) -> None:
    address_hash = optout.hash_address(email)
    InvitationConsent.objects.update_or_create(
        address_hash=address_hash, defaults={"email": email, **proof}
    )
    # The newer answer counts.
    optout.set_opted_out(address_hash, False)


def valid():
    """The consents that count today."""
    return InvitationConsent.objects.filter(
        consented_at__gte=timezone.now() - CONSENT_LASTS
    ).exclude(address_hash__in=OptOut.objects.values("address_hash"))


def _hashes(addresses) -> set[str]:
    return {optout.hash_address(address) for address in addresses if address}


def held_about(addresses):
    return InvitationConsent.objects.filter(address_hash__in=_hashes(addresses))


def sent_to(addresses):
    """Every mailout to these addresses, also one shared with another family."""
    match = Q(pk__in=[])
    for address in addresses:
        if address:
            match |= Q(email__iexact=address)
    return MailoutRecipient.objects.filter(match)


def forget(addresses) -> None:
    """Erasure. A no stays, as a hash, or the person could be mailed again."""
    held_about(addresses).delete()
    # The others belong to a family, and go with it.
    _redact(sent_to(addresses).filter(family=None))


def _redact(recipients) -> None:
    recipients.filter(status=MailoutRecipient.Status.PENDING).update(
        status=MailoutRecipient.Status.FAILED, reason=MailoutRecipient.Reason.STOPPED
    )
    recipients.update(name=REDACTED, email="")


def purge() -> None:
    """Daily, with the rest of the retention run."""
    now = timezone.now()
    InvitationConsent.objects.filter(
        Q(consented_at__lt=now - CONSENT_LASTS)
        | Q(
            address_hash__in=OptOut.objects.filter(
                created_at__lt=now - PROOF_KEPT
            ).values("address_hash")
        )
    ).delete()
    _redact(
        MailoutRecipient.objects.filter(
            family=None, mailout__queued_at__lt=now - PROOF_KEPT
        ).exclude(email="")
    )
