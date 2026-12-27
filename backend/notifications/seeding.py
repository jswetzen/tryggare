"""The first mail provider, from EMAIL_* in the environment.

Runs after every ``migrate``, so at every start, and does nothing once there is
a provider: from then on Django admin decides.
"""

import logging

from django.apps import apps as global_apps
from django.conf import settings

from .secrets import seal

logger = logging.getLogger(__name__)

LETTERMINT_HOST = "smtp.lettermint.co"


def _seed_test_mode(using, apps):
    try:
        MailTestMode = apps.get_model("notifications", "MailTestMode")
    except LookupError:
        return
    MailTestMode.objects.using(using).get_or_create(
        pk=1,
        defaults={
            "enabled": True,
            "addresses": "\n".join(settings.EMAIL_TEST_ADDRESSES),
        },
    )


def seed_mail_provider(using, apps=global_apps, **_kwargs):
    try:
        # As of the migration that just ran, which may be an older one. Absent
        # after ``flush``.
        MailProvider = apps.get_model("notifications", "MailProvider")
    except LookupError:
        return
    if settings.EMAIL_TEST_MODE:
        _seed_test_mode(using, apps)
    providers = MailProvider.objects.using(using)
    if settings.EMAIL_HOST and not providers.exists():
        host = settings.EMAIL_HOST
        providers.create(
            name=host,
            kind="lettermint" if host == LETTERMINT_HOST else "smtp",
            host=host,
            port=settings.EMAIL_PORT,
            username=settings.EMAIL_HOST_USER,
            password_encrypted=seal(settings.EMAIL_HOST_PASSWORD),
            encryption=(
                "tls"
                if settings.EMAIL_USE_SSL
                else "starttls"
                if settings.EMAIL_USE_TLS
                else "none"
            ),
            sender=settings.DEFAULT_FROM_EMAIL,
            postal_address=settings.EMAIL_POSTAL_ADDRESS,
            allows_bulk=settings.EMAIL_ALLOWS_BULK,
            for_registrations=True,
            for_mailouts=True,
        )
        logger.info("Mail provider created from EMAIL_* in the environment")
    if (
        not settings.DEMO_MODE
        and not settings.EMAIL_DISABLED_ACK
        and not providers.filter(for_registrations=True).exists()
    ):
        logger.error(
            "No mail provider for registration mail: verification, payment and "
            "consent mail will be dropped. Add one in Django admin under Mail "
            "providers, or set EMAIL_DISABLED_ACK=true if this is deliberate."
        )
