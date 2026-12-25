"""Passwords and tokens for mail providers: encrypted in the database, and so in
its backups, with a key derived from SECRET_KEY. A new SECRET_KEY makes them
unreadable, and they have to be typed in again."""

from django.views.decorators.debug import sensitive_variables

from imports.encryption import InvalidToken, decrypt_text, encrypt_text


class SecretUnreadable(Exception):
    """Stored with another SECRET_KEY."""


@sensitive_variables()
def seal(secret: str) -> bytes | None:
    return encrypt_text(secret) if secret else None


@sensitive_variables()
def unseal(sealed) -> str:
    if not sealed:
        return ""
    try:
        return decrypt_text(sealed)
    except InvalidToken:
        raise SecretUnreadable("SECRET_KEY has changed") from None
