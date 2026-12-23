"""Composes the transactional messages self-serve registration sends.

Plain text, consistent with notifications/emails.py's existing style — no new
templating layer for a few short messages. Never put allergy/health text here
(see notifications/providers.py's module docstring for why).

Each is written in the registration's own language, whoever or whatever
triggers it.
"""

import logging
from functools import wraps

from django.conf import settings
from django.utils import timezone, translation
from django.utils.formats import date_format
from django.utils.translation import gettext as _

from notifications.emails import send_transactional_email

from .models import Registration
from .swish import payment_instructions

logger = logging.getLogger(__name__)


def _send_or_degrade(
    *, to: str, subject: str, body: str, registration: Registration
) -> bool:
    """Sends, and reports delivery as a value instead of an exception.

    Every caller below runs in a request path *after* the registration or
    payment row has already committed, so letting an SMTP error propagate
    would 500 an operation that actually succeeded — telling the guardian (or
    a staff member confirming a payment) that nothing happened when in fact
    everything did, and inviting them to redo it. The write is the product of
    the request; the email is best-effort on top of it.

    A provider that drops the message without raising (send budget used up,
    email not configured) returns False, which is passed on here. Callers
    surface the False case honestly.

    Deliberately broad: a relay failure reaches us as smtplib.SMTPException,
    but a DNS failure, TLS error, or connection timeout arrives as OSError or
    ssl.SSLError, and none of those should behave differently here. The
    management command ``send_test_email`` bypasses this entirely (it calls
    the provider directly) so an operator testing SMTP still gets a traceback.
    """
    if registration.family.anonymized_at is not None:
        logger.warning(
            "Not sending %r for anonymised registration %s", subject, registration.id
        )
        return False
    try:
        sent = bool(send_transactional_email(to=to, subject=subject, body=body))
    except Exception:
        logger.exception(
            "Failed to send %r for registration %s (%s) to %s — the registration "
            "itself is unaffected.",
            subject,
            registration.reference_code,
            registration.id,
            to,
        )
        return False
    if not sent:
        logger.error(
            "Email %r for registration %s (%s) was not sent",
            subject,
            registration.reference_code,
            registration.id,
        )
    return sent


def _in_guardians_language(send):
    @wraps(send)
    def wrapper(registration: Registration, *args, **kwargs):
        with translation.override(registration.locale):
            return send(registration, *args, **kwargs)

    return wrapper


@_in_guardians_language
def send_verification_email(registration: Registration, token: str) -> bool:
    verify_url = f"{settings.FRONTEND_BASE_URL}/register/verify/{token}"
    subject = _("Confirm your registration for %(event)s") % {
        "event": registration.event.name
    }
    body = _(
        "Thanks for registering for %(event)s!\n\n"
        "Please confirm your email address by visiting the link below:\n"
        "%(url)s\n\n"
        "This link expires in 48 hours. Your reference code is %(code)s."
    ) % {
        "event": registration.event.name,
        "url": verify_url,
        "code": registration.reference_code,
    }
    return _send_or_degrade(
        to=registration.contact_email,
        subject=subject,
        body=body,
        registration=registration,
    )


@_in_guardians_language
def send_confirmation_email(registration: Registration) -> bool:
    subject = _("Registration confirmed: %(event)s") % {
        "event": registration.event.name
    }
    body = _(
        "Your registration for %(event)s is confirmed. Your reference code is %(code)s."
    ) % {"event": registration.event.name, "code": registration.reference_code}
    return _send_or_degrade(
        to=registration.contact_email,
        subject=subject,
        body=body,
        registration=registration,
    )


def _deadline(registration: Registration) -> str:
    """When the unpaid sweep cancels, on a Swedish clock whatever timezone is
    active, in the language that is."""
    local = timezone.localtime(registration.expires_at, timezone.get_default_timezone())
    return _("%(date)s at %(time)s (Swedish time)") % {
        "date": date_format(local, "j F Y"),
        "time": date_format(local, "H:i"),
    }


def _how_to_pay(registration: Registration, instructions: dict) -> list[str]:
    """Deadline, reference and payment ways, as body lines."""
    status_url = (
        f"{settings.FRONTEND_BASE_URL}/register/payment-status"
        f"?ref={registration.reference_code}"
    )
    lines = [
        "",
        _(
            "Pay by %(deadline)s. After that the registration is cancelled "
            "automatically."
        )
        % {"deadline": _deadline(registration)},
        "",
        _("Your reference code is %(code)s.") % {"code": registration.reference_code},
    ]
    if instructions["swish_url"]:
        lines += [
            "",
            _("Pay with Swish: %(url)s") % {"url": instructions["swish_url"]},
        ]
    if instructions["bankgiro_number"]:
        lines += [
            "",
            _("Or pay via Bankgiro to %(bankgiro)s, using %(code)s as the message.")
            % {
                "bankgiro": instructions["bankgiro_number"],
                "code": registration.reference_code,
            },
        ]
    lines += [
        "",
        _("Check your payment status any time at: %(url)s") % {"url": status_url},
    ]
    return lines


@_in_guardians_language
def send_payment_reminder_email(registration: Registration) -> bool:
    instructions = payment_instructions(registration.payment)
    lines = [
        _(
            "We have not yet received the full payment for your registration "
            "for %(event)s. %(amount)s %(currency)s is left to pay."
        )
        % {
            "event": registration.event.name,
            "amount": instructions["amount"],
            "currency": instructions["currency"],
        },
        *_how_to_pay(registration, instructions),
        "",
        _(
            "If you have just paid, you can ignore this email. It can take a "
            "few days before the organiser sees the payment."
        ),
    ]
    return _send_or_degrade(
        to=registration.contact_email,
        subject=_("Reminder: payment needed for %(event)s")
        % {"event": registration.event.name},
        body="\n".join(lines),
        registration=registration,
    )


@_in_guardians_language
def send_payment_instructions_email(registration: Registration) -> bool:
    """Sent instead of send_confirmation_email() when a paid-event
    registration reaches pending_payment. Plain text only, consistent with
    notifications/providers.py's protocol — the Swish link is included as a
    plain clickable URL (opened on the guardian's own phone, which has the
    Swish app installed) rather than an embedded QR image, since that would
    require extending the NotificationProvider protocol with attachment
    support for a case a plain link already covers."""
    instructions = payment_instructions(registration.payment)
    subject = _("Payment needed to confirm your registration: %(event)s") % {
        "event": registration.event.name
    }
    lines = [
        _(
            "Your registration for %(event)s is verified, but not yet "
            "confirmed — payment of %(amount)s %(currency)s is needed first."
        )
        % {
            "event": registration.event.name,
            "amount": instructions["amount"],
            "currency": instructions["currency"],
        },
        *_how_to_pay(registration, instructions),
    ]
    return _send_or_degrade(
        to=registration.contact_email,
        subject=subject,
        body="\n".join(lines),
        registration=registration,
    )


@_in_guardians_language
def send_under_review_email(registration: Registration) -> bool:
    """For pending_review. Says nothing about why: the reason is a match with
    another family, which is not this reader's to know."""
    subject = _("We are reviewing your registration: %(event)s") % {
        "event": registration.event.name
    }
    body = _(
        "Thanks for confirming your email address. The organiser needs to "
        "review your registration for %(event)s before it is complete. You do "
        "not need to do anything now, we will contact you.\n\n"
        "Your reference code is %(code)s."
    ) % {"event": registration.event.name, "code": registration.reference_code}
    return _send_or_degrade(
        to=registration.contact_email,
        subject=subject,
        body=body,
        registration=registration,
    )


@_in_guardians_language
def send_cancellation_email(registration: Registration, *, unpaid: bool) -> bool | None:
    """Tells the guardian a registration was cancelled, by the unpaid sweep or
    by staff. Promises no refund: that is between them and the organiser.

    None when no mail is due: the address was never confirmed, so it may be a
    stranger's, or the event is over."""
    if (
        registration.verified_at is None
        or registration.event.end_date < timezone.localdate()
    ):
        return None

    names = {"event": registration.event.name, "code": registration.reference_code}
    if unpaid:
        body = _(
            "Your registration for %(event)s has been cancelled, because we "
            "had not received the full payment in time. Your reference code "
            "was %(code)s.\n\n"
            "If you have paid, or still want to take part, please contact the "
            "organiser."
        )
    else:
        body = _(
            "The organiser has cancelled your registration for %(event)s. Your "
            "reference code was %(code)s.\n\n"
            "If you have questions, for example about a payment, please contact "
            "the organiser."
        )
    return _send_or_degrade(
        to=registration.contact_email,
        subject=_("Registration cancelled: %(event)s") % names,
        body=body % names,
        registration=registration,
    )
