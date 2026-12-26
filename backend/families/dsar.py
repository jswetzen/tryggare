"""
GDPR data-subject-rights helpers (DSAR) and PII scrubbing.

Two distinct operations share PII logic here:

* Right to access / portability: ``build_family_export`` produces a complete
  JSON dump of everything Tryggare holds about a family (parents, children,
  tickets, registrations with payments, check-in history, and the audit-log
  entries about any of them).
* Right to erasure / retention: ``scrub_family`` and ``scrub_family_audit_logs``
  redact PII in place. Retention (``anonymize_expired_data``) calls these to
  anonymise inactive families while keeping rows for aggregate/safeguarding
  integrity; DSAR erasure scrubs the audit trail before hard-deleting the
  family itself.
"""

from __future__ import annotations

import csv
import io

from django.db.models import Q
from django.utils import timezone

REDACTED = "REDACTED"

# Stands in for a scrubbed Registration.contact_email, which cannot be blank.
# ".invalid" is reserved (RFC 2606): no such address can ever receive mail.
ANONYMIZED_EMAIL = "anonymized@anonymized.invalid"

# Keys inside AuditLog.details that embed a member's name (written by
# checkins/views.py, events/signals.py, events/views.py and events/admin.py).
_AUDIT_PII_KEYS = ("child_name", "picked_up_by", "attendee_name", "attendee")


# Consent columns repeated for parents and children in the CSV export.
_CSV_CONSENT = (
    "health_consent_status",
    "health_consent_at",
    "health_consent_notice_version",
)


def build_family_export(family) -> dict:
    """
    Build a complete export of everything held about ``family``.

    Reuses the existing nested serializer for family/parent/child PII and
    appends tickets, registrations, check-in history and audit-log entries
    that reference the family. The result is JSON-serializable (DRF ``Response`` or
    ``json.dumps``).
    """
    # Imported here to avoid a circular import (serializers import models).
    from checkins.models import CheckInRecord
    from .serializers import FamilyDetailSerializer

    data = dict(FamilyDetailSerializer(family).data)

    # The serializers mask health text for viewers who may not change it. This
    # export is gated on its own permission and must be complete.
    for key, people in (("parents", family.parents), ("children", family.children)):
        text = {str(p.pk): p for p in people.all()}
        for row in data[key]:
            row["allergies"] = text[row["id"]].allergies
            row["notes"] = text[row["id"]].notes

    data["tickets"] = _export_tickets(family)
    data["registrations"] = _export_registrations(family)
    data["mailouts"] = _export_mailouts(family)
    data["unsubscribed_addresses"] = _unsubscribed_addresses(family)
    data["invitation_consents"] = _export_invitation_consents(family)

    checkins = (
        CheckInRecord.objects.filter(attendee__family=family)
        .select_related("attendee", "session", "check_in_staff", "check_out_staff")
        .order_by("check_in_time")
    )
    data["checkin_history"] = [
        {
            "id": str(r.id),
            "child_id": str(r.attendee_id),
            "child_name": f"{r.attendee.first_name} {r.attendee.last_name}",
            "session": r.session.name,
            "check_in_time": r.check_in_time.isoformat() if r.check_in_time else None,
            "check_out_time": r.check_out_time.isoformat()
            if r.check_out_time
            else None,
            "picked_up_by": r.picked_up_by or "",
            "supervised": r.supervised,
        }
        for r in checkins
    ]

    data["audit_logs"] = [
        {
            "timestamp": log.timestamp.isoformat() if log.timestamp else None,
            "action": log.action,
            "entity_type": log.entity_type,
            "entity_id": log.entity_id,
            # granted_by is a staff member's username, not the family's data.
            "details": {
                key: value
                for key, value in (log.details or {}).items()
                if key != "granted_by"
            },
            "source_ip": log.source_ip,
        }
        for log in family_audit_logs(family).order_by("timestamp")
    ]

    data["exported_at"] = timezone.now().isoformat()
    return data


def _export_tickets(family) -> list[dict]:
    from events.models import EventTicket, SessionTicket

    def rows(model, target):
        return [
            {
                "id": str(t.id),
                "attendee_id": str(t.attendee_id),
                "attendee_name": str(t.attendee),
                "event": (t.event if target == "event" else t.session.event).name,
                "session": t.session.name if target == "session" else None,
                "ticket_type": t.ticket_type.name if t.ticket_type else None,
                "external_ticket_code": t.external_ticket_code,
                "price_at_registration": _text(t.price_at_registration),
                "registration_id": _text(t.registration_id),
            }
            for t in model.objects.filter(attendee__family=family).select_related(
                "attendee",
                "ticket_type",
                "event" if target == "event" else "session__event",
            )
        ]

    return rows(EventTicket, "event") + rows(SessionTicket, "session")


def _export_registrations(family) -> list[dict]:
    registrations = (
        family.registrations.select_related("event", "promo_code", "payment")
        .prefetch_related(
            "guardian_only_parents",
            "extras__extra",
            "extras__choice",
            "payment__events",
        )
        .order_by("submitted_at")
    )
    return [
        {
            "id": str(r.id),
            "reference_code": r.reference_code,
            "event": r.event.name,
            "status": r.status,
            "contact_email": r.contact_email,
            "submitted_at": _iso(r.submitted_at),
            "verified_at": _iso(r.verified_at),
            "expires_at": _iso(r.expires_at),
            "promo_code": r.promo_code.code if r.promo_code else None,
            "discount_amount": str(r.discount_amount),
            "guardian_only_parent_ids": [
                str(p.pk) for p in r.guardian_only_parents.all()
            ],
            "extras": [
                {
                    "name": e.extra.name,
                    "choice": e.choice.label if e.choice else None,
                    "attendee_id": _text(e.attendee_id),
                    "quantity": e.quantity,
                    "price_at_registration": str(e.price_at_registration),
                }
                for e in r.extras.all()
            ],
            "payment": _export_payment(getattr(r, "payment", None)),
        }
        for r in registrations
    ]


def _addresses(family) -> set[str]:
    return {
        *(p.email for p in family.parents.all() if p.email),
        *(r.contact_email for r in family.registrations.all()),
    }


def forget_invitations(family) -> None:
    """Erasure only, before the family is deleted: a consent to invitations is
    meant to outlive the retention run."""
    from mailouts import invitations
    from notifications import testmode

    invitations.forget(_addresses(family))
    testmode.forget(_addresses(family))


def _export_invitation_consents(family) -> list[dict]:
    from mailouts import invitations

    return [
        {
            "email": c.email,
            "name": c.name,
            "source": c.source,
            "agreed_at": c.event_name,
            "wording": c.wording,
            "consented_at": _iso(c.consented_at),
            "confirmed_at": _iso(c.confirmed_at),
        }
        for c in invitations.held_about(_addresses(family))
    ]


def _export_mailouts(family) -> list[dict]:
    from mailouts import invitations

    return [
        {
            "event": r.mailout.event.name,
            "subject": r.mailout.subject,
            "body": r.mailout.body,
            # At an address two families share, the name is the other one's.
            "name": r.name if r.family_id in (None, family.pk) else "",
            "email": r.email,
            "status": r.status,
            "attempted_at": _iso(r.attempted_at),
        }
        for r in (
            family.mailout_recipients.all() | invitations.sent_to(_addresses(family))
        )
        .select_related("mailout__event")
        .order_by("mailout__queued_at")
    ]


def _unsubscribed_addresses(family) -> list[str]:
    from mailouts.optout import opted_out

    return sorted(opted_out(_addresses(family)))


def _export_payment(payment) -> dict | None:
    if payment is None:
        return None
    return {
        "amount": str(payment.amount),
        "currency": payment.currency,
        "method": payment.method,
        "status": payment.status,
        "paid_at": _iso(payment.paid_at),
        "events": [
            {
                "kind": e.kind,
                "amount": str(e.amount),
                "note": e.note,
                "created_at": _iso(e.created_at),
            }
            for e in sorted(payment.events.all(), key=lambda e: e.created_at)
        ],
    }


def _iso(value) -> str | None:
    return value.isoformat() if value else None


def _text(value) -> str | None:
    return None if value is None else str(value)


def family_export_to_csv(export: dict) -> str:
    """
    Flatten a ``build_family_export`` dict into a single CSV document with a
    section per record type. Returned as a string for an HTTP attachment.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    writer.writerow(["Section", "Field", "Value"])
    for field in ("id", "last_name", "display_name", "last_participation_date"):
        writer.writerow(["family", field, export.get(field, "")])

    writer.writerow([])
    writer.writerow(
        [
            "parent_name",
            "relationship",
            "phone",
            "email",
            "allergies",
            "notes",
            *_CSV_CONSENT,
        ]
    )
    for parent in export.get("parents", []):
        writer.writerow(
            [
                parent.get("name", ""),
                parent.get("relationship_type", ""),
                parent.get("phone", ""),
                parent.get("email", ""),
                parent.get("allergies", ""),
                parent.get("notes", ""),
                *(parent.get(key, "") for key in _CSV_CONSENT),
            ]
        )

    writer.writerow([])
    writer.writerow(
        [
            "child_first_name",
            "child_last_name",
            "birthdate",
            "allergies",
            "notes",
            *_CSV_CONSENT,
        ]
    )
    for child in export.get("children", []):
        writer.writerow(
            [
                child.get("first_name", ""),
                child.get("last_name", ""),
                child.get("birthdate", ""),
                child.get("allergies", ""),
                child.get("notes", ""),
                *(child.get(key, "") for key in _CSV_CONSENT),
            ]
        )

    writer.writerow([])
    ticket_columns = (
        "attendee_name",
        "event",
        "session",
        "ticket_type",
        "external_ticket_code",
        "price_at_registration",
    )
    writer.writerow(["ticket_" + column for column in ticket_columns])
    for ticket in export.get("tickets", []):
        writer.writerow([ticket[column] for column in ticket_columns])

    writer.writerow([])
    registration_columns = (
        "reference_code",
        "event",
        "status",
        "contact_email",
        "submitted_at",
        "verified_at",
        "promo_code",
        "discount_amount",
    )
    writer.writerow(["registration_" + column for column in registration_columns])
    for registration in export.get("registrations", []):
        writer.writerow([registration[column] for column in registration_columns])

    writer.writerow([])
    writer.writerow(["extra_reference_code", "extra", "choice", "quantity", "price"])
    for registration in export.get("registrations", []):
        for extra in registration["extras"]:
            writer.writerow(
                [
                    registration["reference_code"],
                    extra["name"],
                    extra["choice"],
                    extra["quantity"],
                    extra["price_at_registration"],
                ]
            )

    writer.writerow([])
    writer.writerow(
        ["payment_reference_code", "kind", "amount", "currency", "date", "note"]
    )
    for registration in export.get("registrations", []):
        payment = registration["payment"]
        if payment is None:
            continue
        code, currency = registration["reference_code"], payment["currency"]
        writer.writerow([code, "total", payment["amount"], currency, "", ""])
        for event in payment["events"]:
            writer.writerow(
                [
                    code,
                    event["kind"],
                    event["amount"],
                    currency,
                    event["created_at"],
                    event["note"],
                ]
            )

    writer.writerow([])
    mailout_columns = ("event", "subject", "name", "email", "status", "attempted_at")
    writer.writerow(["mailout_" + column for column in mailout_columns])
    for mailout in export.get("mailouts", []):
        writer.writerow([mailout[column] for column in mailout_columns])

    writer.writerow([])
    consent_columns = (
        "email",
        "name",
        "source",
        "agreed_at",
        "consented_at",
        "confirmed_at",
    )
    writer.writerow(["invitation_consent_" + column for column in consent_columns])
    for consent in export.get("invitation_consents", []):
        writer.writerow([consent[column] for column in consent_columns])

    writer.writerow([])
    writer.writerow(["unsubscribed_address"])
    for address in export.get("unsubscribed_addresses", []):
        writer.writerow([address])

    writer.writerow([])
    writer.writerow(
        ["checkin_child", "session", "check_in_time", "check_out_time", "picked_up_by"]
    )
    for record in export.get("checkin_history", []):
        writer.writerow(
            [
                record.get("child_name", ""),
                record.get("session", ""),
                record.get("check_in_time", ""),
                record.get("check_out_time", ""),
                record.get("picked_up_by", ""),
            ]
        )

    return buffer.getvalue()


def scrub_family(family, *, when=None) -> None:
    """
    Redact all PII on ``family`` and its parents/children in place, and scrub
    PII embedded in related check-in records, tickets and registrations. Keeps
    rows, UUIDs, timestamps and foreign keys intact so aggregate/safeguarding
    history stays referentially sound, and reference codes, amounts and the
    payment ledger so the bookkeeping does. Sets ``anonymized_at`` so the
    operation is idempotent.

    Left alone on purpose, pending an owner decision: ``PaymentEvent.note``
    (may be bookkeeping material) and the health-consent fields (evidence).

    Does NOT touch audit logs — call ``scrub_family_audit_logs`` for that.
    """
    from checkins.models import CheckInRecord
    from events.models import EventTicket, SessionTicket

    when = when or timezone.now()

    family.last_name = REDACTED
    family.external_booking_id = None
    family.anonymized_at = when
    family.save(update_fields=["last_name", "external_booking_id", "anonymized_at"])

    for parent in family.parents.all():
        parent.first_name = REDACTED
        parent.last_name = REDACTED
        parent.phone = None
        parent.email = None
        parent.allergies = None
        parent.notes = None
        parent.anonymized_at = when
        parent.save(
            update_fields=[
                "first_name",
                "last_name",
                "phone",
                "email",
                "allergies",
                "notes",
                "anonymized_at",
            ]
        )

    for child in family.children.all():
        child.first_name = REDACTED
        child.last_name = REDACTED
        child.birthdate = None
        child.allergies = None
        child.notes = None
        child.anonymized_at = when
        child.save(
            update_fields=[
                "first_name",
                "last_name",
                "birthdate",
                "allergies",
                "notes",
                "anonymized_at",
            ]
        )

    CheckInRecord.objects.filter(
        attendee__family=family, picked_up_by__isnull=False
    ).update(picked_up_by=REDACTED)
    for ticket_model in (EventTicket, SessionTicket):
        ticket_model.objects.filter(attendee__family=family).update(
            external_ticket_code=None
        )
    family.registrations.update(contact_email=ANONYMIZED_EMAIL)
    family.mailout_recipients.filter(status="pending").update(
        status="failed", reason="stopped"
    )
    family.mailout_recipients.update(name=REDACTED, email="")


def family_audit_logs(family):
    """Every AuditLog row about ``family``, its members, or their tickets,
    registrations and payments. Reads the ids live, so ask before deleting."""
    from checkins.models import AuditLog
    from events.models import EventTicket, SessionTicket

    def ids(queryset, field="pk"):
        return [str(pk) for pk in queryset.values_list(field, flat=True)]

    # child_id also holds a parent's id: adults check in through the same view.
    attendees = ids(family.attendees)
    registrations = ids(family.registrations)
    payments = ids(family.registrations.filter(payment__isnull=False), "payment__pk")
    tickets = ids(EventTicket.objects.filter(attendee__family=family)) + ids(
        SessionTicket.objects.filter(attendee__family=family)
    )
    return AuditLog.objects.filter(
        Q(details__child_id__in=attendees)
        | Q(details__attendee_id__in=attendees)
        | Q(entity_type="Family", entity_id=str(family.pk))
        | Q(entity_type__in=("Child", "Parent"), entity_id__in=attendees)
        | Q(entity_type__in=("EventTicket", "SessionTicket"), entity_id__in=tickets)
        | Q(entity_type="Registration", entity_id__in=registrations)
        | Q(entity_type="Payment", entity_id__in=payments)
    )


def scrub_family_audit_logs(family, *, dry_run: bool = False) -> int:
    """
    Redact the names embedded in ``AuditLog.details`` for this family, and the
    IP address and session of rows nobody was logged in for (the guardian's
    own). Returns the number of log rows modified. Call before deleting the
    family: the rows are found through its members' ids.
    """
    modified = 0
    for log in family_audit_logs(family):
        details = log.details or {}
        changed = False
        for key in _AUDIT_PII_KEYS:
            if details.get(key) and details[key] != REDACTED:
                details[key] = REDACTED
                changed = True
        if log.user_id is None and (log.source_ip or log.session_id):
            log.source_ip = None
            log.session_id = None
            changed = True
        if changed:
            if not dry_run:
                log.save(update_fields=["details", "source_ip", "session_id"])
            modified += 1
    return modified
