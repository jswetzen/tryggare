"""Makes sending a public form cost the browser some computing.

The server hides a number and the browser has to find it by trying them all, so
filling in forms in bulk gets slow while a guardian notices nothing. No third
party is involved and nothing about the visitor is used.

To protect another public view, put ``@requires_proof_of_work`` closest to the
function (in a class: ``@method_decorator(requires_proof_of_work)`` on ``post``)
and post to it with ``postWithProofOfWork`` (frontend ``lib/api/proofOfWork.ts``).
"""

import functools
import hashlib
import secrets

from django.conf import settings
from django.core import signing
from django.core.cache import cache
from django.utils.translation import gettext as _
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

HEADER = "X-Proof-Of-Work"
MAX_AGE_SECONDS = 10 * 60
_SIGNING_SALT = "proof-of-work"


def _digest(prefix: str, number: str) -> str:
    return hashlib.sha256(f"{prefix}{number}".encode()).hexdigest()


def new_challenge() -> dict:
    prefix = secrets.token_hex(16)
    number = secrets.randbelow(settings.PROOF_OF_WORK_MAX + 1)
    digest = _digest(prefix, str(number))
    return {
        "prefix": prefix,
        "digest": digest,
        "max": settings.PROOF_OF_WORK_MAX,
        "token": signing.dumps([prefix, digest], salt=_SIGNING_SALT),
    }


def _is_solved(answer: str) -> bool:
    """``answer`` is "<token>:<number>". Each challenge can be used once."""
    token, _sep, number = answer.rpartition(":")
    try:
        prefix, digest = signing.loads(
            token, salt=_SIGNING_SALT, max_age=MAX_AGE_SECONDS
        )
    except signing.BadSignature:
        return False
    if _digest(prefix, number) != digest:
        return False
    return cache.add(f"proof-of-work:{prefix}", True, MAX_AGE_SECONDS)


def requires_proof_of_work(view):
    @functools.wraps(view)
    def wrapped(request, *args, **kwargs):
        if settings.PROOF_OF_WORK_MAX and not _is_solved(
            request.headers.get(HEADER, "")
        ):
            raise ValidationError(
                {
                    "detail": _(
                        "We could not check that this came from the form. Please "
                        "try again. If it still fails, reload the page."
                    )
                }
            )
        return view(request, *args, **kwargs)

    return wrapped


@api_view(["GET"])
@permission_classes([AllowAny])
# Cheap to answer, and many families can share one address at a venue.
@throttle_classes([])
def proof_of_work_challenge(request):
    response = Response(new_challenge())
    response["Cache-Control"] = "no-store"
    return response
