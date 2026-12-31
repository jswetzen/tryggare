"""Limits password guessing on every way to log in, the Django admin included.

Listed first in AUTHENTICATION_BACKENDS, so it runs for each ``authenticate()``
call. It has no ``get_user`` because Django would then pick it as a session
backend. Counts live in the process-local cache: production runs one daphne
process.
"""

from django.contrib.auth.signals import user_login_failed
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.dispatch import receiver

WINDOW_SECONDS = 15 * 60
MAX_FAILURES_PER_ACCOUNT = 10
# Loose because a whole venue's staff can share one address.
MAX_FAILURES_PER_ADDRESS = 50


def _limits(request, username):
    # The proxy appends the address it saw, so only the last entry is trusted.
    forwarded = request.META.get("HTTP_X_FORWARDED_FOR", "").split(",")[-1].strip()
    address = forwarded or request.META.get("REMOTE_ADDR", "")
    account = str(username or "").lower()[:150]
    return [
        (f"login-failures:{address}", MAX_FAILURES_PER_ADDRESS),
        (
            f"login-failures:{address}:{account.encode().hex()}",
            MAX_FAILURES_PER_ACCOUNT,
        ),
    ]


class LoginThrottleBackend:
    def authenticate(self, request, username=None, **credentials):
        if request is not None and any(
            cache.get(key, 0) >= limit for key, limit in _limits(request, username)
        ):
            raise PermissionDenied
        return None


@receiver(user_login_failed)
def _count_failure(sender, credentials, request=None, **kwargs):
    if request is None:
        return
    for key, _limit in _limits(request, credentials.get("username")):
        # add() then incr() keeps the window counted from the first failure.
        if not cache.add(key, 1, WINDOW_SECONDS):
            cache.incr(key)
