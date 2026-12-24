from django.utils.translation import gettext_lazy as _
from rest_framework import serializers

from .models import Event, EventTicket, Session, SessionTicket, Ticket


class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = [
            "id",
            "name",
            "start_date",
            "end_date",
            "registration_window_status",
        ]
        read_only_fields = ["id", "registration_window_status"]

    def validate(self, attrs):
        # The model's rule for the two dates; a partial update may send only one.
        start = attrs.get("start_date", getattr(self.instance, "start_date", None))
        end = attrs.get("end_date", getattr(self.instance, "end_date", None))
        if start and end and end < start:
            raise serializers.ValidationError(
                {"end_date": [_("The end date is before the start date.")]}
            )
        return attrs


class SessionSerializer(serializers.ModelSerializer):
    event_name = serializers.CharField(source="event.name", read_only=True)
    effective_ticket_rule = serializers.CharField(read_only=True)

    class Meta:
        model = Session
        fields = [
            "id",
            "name",
            "start_time",
            "end_time",
            "is_active",
            "ticket_rule",
            "effective_ticket_rule",
            "adults_not_checked_in",
            "event",
            "event_name",
        ]
        read_only_fields = ["id"]

    def validate_event(self, value):
        # Moving a session would strand its extras and ticket-type bundles.
        if self.instance is not None and value != self.instance.event:
            raise serializers.ValidationError(
                _("A session cannot be moved to another event.")
            )
        return value


class DoorGrantSerializer(serializers.Serializer):
    """Body of both ``grant/`` actions: who, and the session being checked into.
    The event is derived from the session, so there is no ``event`` field."""

    child = serializers.PrimaryKeyRelatedField(
        source="attendee",
        queryset=EventTicket._meta.get_field("attendee").related_model.objects.all(),
    )
    session = serializers.PrimaryKeyRelatedField(
        queryset=Session.objects.select_related("event")
    )


class TicketSerializer(serializers.ModelSerializer):
    """
    DEPRECATED: Use EventTicketSerializer or SessionTicketSerializer instead.
    This serializer is maintained for backwards compatibility only.
    """

    child = serializers.PrimaryKeyRelatedField(
        source="attendee",
        queryset=Ticket._meta.get_field("attendee").related_model.objects.all(),
    )
    child_name = serializers.SerializerMethodField()
    session_name = serializers.CharField(
        source="session.name", read_only=True, allow_null=True
    )

    class Meta:
        model = Ticket
        fields = ["id", "type", "child", "child_name", "session", "session_name"]
        read_only_fields = ["id"]

    def get_child_name(self, obj):
        return f"{obj.attendee.first_name} {obj.attendee.last_name}"


class EventTicketSerializer(serializers.ModelSerializer):
    """
    Serializer for event tickets (passes that grant access to all sessions in an event).
    """

    # Keep JSON key "child" for frontend back-compat; maps to attendee FK.
    child = serializers.PrimaryKeyRelatedField(
        source="attendee",
        queryset=EventTicket._meta.get_field("attendee").related_model.objects.all(),
    )
    child_name = serializers.SerializerMethodField()
    event_name = serializers.CharField(source="event.name", read_only=True)
    ticket_type = serializers.SerializerMethodField()

    class Meta:
        model = EventTicket
        fields = [
            "id",
            "child",
            "child_name",
            "event",
            "event_name",
            "ticket_type",
            "external_ticket_code",
        ]
        read_only_fields = ["id", "external_ticket_code"]

    def get_child_name(self, obj) -> str:
        return f"{obj.attendee.first_name} {obj.attendee.last_name}"

    def get_ticket_type(self, obj) -> str:
        return "EVENT_PASS"


class SessionTicketSerializer(serializers.ModelSerializer):
    """
    Serializer for session tickets (tickets that grant access to a specific session).
    """

    # Keep JSON key "child" for frontend back-compat; maps to attendee FK.
    child = serializers.PrimaryKeyRelatedField(
        source="attendee",
        queryset=SessionTicket._meta.get_field("attendee").related_model.objects.all(),
    )
    child_name = serializers.SerializerMethodField()
    session_name = serializers.CharField(source="session.name", read_only=True)
    event_name = serializers.CharField(source="session.event.name", read_only=True)
    ticket_type = serializers.SerializerMethodField()

    class Meta:
        model = SessionTicket
        fields = [
            "id",
            "child",
            "child_name",
            "session",
            "session_name",
            "event_name",
            "ticket_type",
            "external_ticket_code",
        ]
        read_only_fields = ["id", "external_ticket_code"]

    def get_child_name(self, obj) -> str:
        return f"{obj.attendee.first_name} {obj.attendee.last_name}"

    def get_ticket_type(self, obj) -> str:
        return "SESSION_TICKET"
