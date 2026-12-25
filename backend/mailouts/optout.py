"""Unsubscribing from mailouts, the same way whichever server sends them.

An address is kept only as a hash. It has to outlive the family's data, or a
family that was erased would be mailed again the next time it registers.
"""

import hashlib
from base64 import urlsafe_b64encode

from django.conf import settings
from django.core.signing import BadSignature, Signer

from .models import OptOut

_signer = Signer(sep=".", salt="mailouts.unsubscribe")


def hash_address(email: str) -> str:
    digest = hashlib.sha256(email.strip().lower().encode()).digest()
    return urlsafe_b64encode(digest).decode().rstrip("=")


def link(email: str) -> str:
    """The page where the owner of ``email`` unsubscribes. The link names no
    address, and works for as long as SECRET_KEY stays the same."""
    return (
        f"{settings.FRONTEND_BASE_URL}/unsubscribe/{_signer.sign(hash_address(email))}"
    )


def example_link() -> str:
    """For the preview: a real one would let staff unsubscribe the recipient."""
    return f"{settings.FRONTEND_BASE_URL}/unsubscribe/\u2026"


def read(token: str) -> str | None:
    """The hash in a link's token, or None if the token is not ours."""
    try:
        return _signer.unsign(token)
    except BadSignature:
        return None


def has_opted_out(address_hash: str) -> bool:
    return OptOut.objects.filter(address_hash=address_hash).exists()


def set_opted_out(address_hash: str, opted_out: bool) -> None:
    if opted_out:
        OptOut.objects.get_or_create(address_hash=address_hash)
    else:
        OptOut.objects.filter(address_hash=address_hash).delete()


def opt_out(email: str) -> None:
    set_opted_out(hash_address(email), True)


def opted_out(emails) -> set[str]:
    """Those of ``emails`` that have unsubscribed."""
    hashes = {email: hash_address(email) for email in emails if email}
    found = set(
        OptOut.objects.filter(address_hash__in=hashes.values()).values_list(
            "address_hash", flat=True
        )
    )
    return {email for email, address_hash in hashes.items() if address_hash in found}
