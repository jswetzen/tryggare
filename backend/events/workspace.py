"""The event page's API: one event's setup at a glance, and what the event
assistant leaves to people.

The assistant (``docs/event-assistant-plan.md``) writes most setups, but by
design it starts from an event that exists, never opens registration, and stops
once someone has registered. So this adds an overview to check its work against,
copying an event, and opening and closing registration. Editing individual
ticket types, extras and codes by hand stays in Django admin.
"""

from django.core.exceptions import ValidationError as DjangoValidationError
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers, status
from rest_framework.permissions import BasePermission
from rest_framework.response import Response
from rest_framework.views import APIView

from .event_spec import SpecError, apply_blockers, check_setup
from .event_spec._export import keyed_rows
from .models import Event, Extra, PromoCode, Session, TicketType
from .services import COPY_PERMISSIONS, VIEW_PERMISSIONS, copy_event_with_warnings


class _HasPermissions(BasePermission):
    """All of ``view.required_permissions``."""

    def has_permission(self, request, view):
        return request.user.has_perms(view.required_permissions)


class _EventView(APIView):
    permission_classes = [_HasPermissions]
    required_permissions = VIEW_PERMISSIONS

    def get_event(self, event_id):
        return get_object_or_404(Event, pk=event_id)


class _SessionRow(serializers.ModelSerializer):
    class Meta:
        model = Session
        fields = ["id", "name", "start_time", "end_time"]


class _TicketTypeRow(serializers.ModelSerializer):
    class Meta:
        model = TicketType
        fields = ["id", "name", "price", "capacity", "is_active", "is_hidden"]


class _ExtraRow(serializers.ModelSerializer):
    class Meta:
        model = Extra
        fields = ["id", "name", "price", "is_active"]


class _PromoCodeRow(serializers.ModelSerializer):
    class Meta:
        model = PromoCode
        fields = ["id", "code", "uses_count", "max_uses", "is_active"]


class RegistrationWindowSerializer(serializers.ModelSerializer):
    """Both times, always together: whether one is valid depends on the other.

    A time without an offset is read as Swedish time (``TIME_ZONE``), and times
    are returned with the Swedish offset, so the page never converts them.
    """

    class Meta:
        model = Event
        fields = [
            "registration_opens_at",
            "registration_closes_at",
            "registration_window_status",
        ]
        read_only_fields = ["registration_window_status"]
        extra_kwargs = {
            "registration_opens_at": {"required": True},
            "registration_closes_at": {"required": True},
        }

    def validate(self, attrs):
        try:
            Event(**attrs).clean()
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.message_dict) from exc
        return attrs


class CopyEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = ["name", "start_date"]


_ROWS = {
    "sessions": _SessionRow,
    "ticket_types": _TicketTypeRow,
    "extras": _ExtraRow,
    "promo_codes": _PromoCodeRow,
}


def _setup(event) -> dict:
    """The event's rows by kind, and what the setup check says about them."""
    try:
        check = check_setup(event)
    except SpecError as exc:
        # A row that points at another event: there is no spec to check further.
        check = {"errors": exc.errors, "warnings": []}
    rows = {
        kind: serializer(getattr(event, kind).all(), many=True).data
        for kind, serializer in _ROWS.items()
    }
    rows["sessions"] = sorted(rows["sessions"], key=lambda row: row["start_time"])
    return {**rows, "check": check}


def _draft_setup(event, draft) -> tuple[dict, dict]:
    """``(setup, draft)`` with the assistant's draft in place, as the preview of the
    registration page shows it. Each row says how it differs from what is saved.
    Raises ``SpecError`` when the draft no longer fits the event."""
    # Imported here: both apps import events.
    from assistant.views import is_stale
    from registrations.form_spec import build_form_spec_from_draft

    saved_keys = {
        str(row.obj.pk): (kind, row.key)
        for kind, rows in keyed_rows(event).items()
        if kind in _ROWS
        for row in rows
    }
    setup, diff, _warnings = build_form_spec_from_draft(draft["spec"], event, _setup)
    changed = {
        # A changed choice is a change to the extra that owns it.
        ("extras", d["parent"]) if d["kind"] == "choices" else (d["kind"], d["key"])
        for d in diff
    }
    for kind in _ROWS:
        for row in setup[kind]:
            if row["id"] not in saved_keys:
                row["change"] = "added"
            elif saved_keys[row["id"]] in changed:
                row["change"] = "changed"
    removed = [
        {"kind": d["kind"], "name": d["old"].get("name") or d["old"].get("code")}
        for d in diff
        if d["change"] == "removed" and d["kind"] in _ROWS
    ]
    return setup, {"stale": is_stale(event, draft), "usable": True, "removed": removed}


def _assistant(user, event) -> dict:
    """``{"status", "blockers"}``: whether the page should offer the assistant."""
    from assistant.models import LLMProvider
    from assistant.permissions import lacks_permission

    if not LLMProvider.load().enabled:
        return {"status": "off", "blockers": []}
    if lacks_permission(user):
        return {"status": "forbidden", "blockers": []}
    blockers = [b["code"] for b in apply_blockers(event)]
    return {"status": "blocked" if blockers else "ready", "blockers": blockers}


class EventOverviewView(_EventView):
    """``GET /api/events/<id>/overview/``. Counts bookings; names nobody.

    While this user has an unsaved draft from the assistant, ``setup`` is the draft,
    so this page and the registration preview always show the same thing. The name,
    dates and registration window are the saved ones: they are what is live.
    """

    def get(self, request, event_id):
        event = self.get_event(event_id)
        assistant = _assistant(request.user, event)
        conversation = (
            event.assistant_conversations.filter(user=request.user).first()
            if assistant["status"] == "ready"
            else None
        )
        draft = conversation.draft if conversation else None
        if draft:
            try:
                setup, draft = _draft_setup(event, draft)
            except SpecError:
                setup = _setup(event)
                draft = {"stale": True, "usable": False, "removed": []}
        else:
            setup = _setup(event)
        return Response(
            {
                "id": str(event.pk),
                "name": event.name,
                "start_date": event.start_date,
                "end_date": event.end_date,
                **RegistrationWindowSerializer(event).data,
                "registrations": event.registrations.exclude(
                    status="cancelled"
                ).count(),
                "setup": setup,
                "draft": draft or None,
                "assistant": assistant,
            }
        )


class RegistrationWindowView(_EventView):
    """Opening and closing registration, the step no spec may take.

    ``PUT`` sets both times. ``POST {"action": "open" | "close"}`` does it now, by
    the server's clock rather than the phone's.
    """

    required_permissions = ("events.change_event",)

    def put(self, request, event_id):
        return self._save(self.get_event(event_id), request.data)

    def post(self, request, event_id):
        event = self.get_event(event_id)
        now = timezone.now()
        opens, closes = event.registration_opens_at, event.registration_closes_at
        action = request.data.get("action")
        if action == "open":
            opens = now
            # A deadline that has passed would keep it closed.
            closes = closes if closes and closes > now else None
        elif action == "close":
            opens = min(opens, now) if opens else None
            closes = now
        else:
            raise serializers.ValidationError({"action": ["open | close"]})
        return self._save(
            event, {"registration_opens_at": opens, "registration_closes_at": closes}
        )

    def _save(self, event, data):
        serializer = RegistrationWindowSerializer(event, data=data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data)


class EventCopyView(_EventView):
    """``POST /api/events/<id>/copy/``: last year's setup on a new date."""

    required_permissions = VIEW_PERMISSIONS + COPY_PERMISSIONS

    def post(self, request, event_id):
        source = self.get_event(event_id)
        body = CopyEventSerializer(data=request.data)
        body.is_valid(raise_exception=True)
        try:
            event, _warnings = copy_event_with_warnings(source, **body.validated_data)
        except SpecError as exc:
            return Response(
                {"error": " ".join(e["message"] for e in exc.errors)},
                status=status.HTTP_409_CONFLICT,
            )
        # The warnings are the new event's own setup warnings; its page shows them.
        return Response({"id": str(event.pk)}, status=status.HTTP_201_CREATED)
