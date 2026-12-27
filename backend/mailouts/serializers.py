from django.db.models import Count
from django.utils.translation import gettext as _
from rest_framework import serializers

from notifications.bulk import blocked_reason

from . import audience
from .models import Mailout, MailoutRecipient, SavedFilter
from .sending import CAN_BE_RETRIED
from .text import unknown_fill_ins


class _FilteredSerializer(serializers.ModelSerializer):
    """A row with ``criteria`` on its own event, which cannot change."""

    sentence = serializers.SerializerMethodField()

    def get_sentence(self, obj) -> str | None:
        """None when the filter is broken: "needs attention"."""
        if getattr(obj, "kind", None) == Mailout.Kind.INVITATION:
            return audience.invitation_sentence(obj.event)
        try:
            return audience.sentence(obj.event, obj.criteria)
        except audience.BrokenFilter:
            return None

    def validate_event(self, event):
        if self.instance and self.instance.event != event:
            raise serializers.ValidationError(_("The event cannot be changed."))
        return event

    def validate(self, attrs):
        if "criteria" in attrs or not self.instance:
            event = attrs.get("event") or self.instance.event
            try:
                attrs["criteria"] = audience.clean(event, attrs.get("criteria", {}))
            except audience.BrokenFilter as exc:
                raise serializers.ValidationError({"criteria": [str(exc)]}) from exc
        return attrs


class SavedFilterSerializer(_FilteredSerializer):
    class Meta:
        model = SavedFilter
        fields = ["id", "event", "name", "criteria", "sentence", "created_at"]
        read_only_fields = ["created_at"]
        # Replaced by validate(), whose message a person can act on.
        validators = []

    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "name" in attrs:
            event = attrs.get("event") or self.instance.event
            others = SavedFilter.objects.filter(event=event, name__iexact=attrs["name"])
            if self.instance:
                others = others.exclude(pk=self.instance.pk)
            if others.exists():
                raise serializers.ValidationError(
                    {"name": [_("There is already a filter with that name.")]}
                )
        return attrs


class MailoutSerializer(_FilteredSerializer):
    event_name = serializers.CharField(source="event.name", read_only=True)
    results = serializers.SerializerMethodField()
    # Why one that is being sent stands still, such as a pause.
    blocked = serializers.SerializerMethodField()
    can_retry = serializers.SerializerMethodField()

    class Meta:
        model = Mailout
        fields = [
            "id",
            "event",
            "event_name",
            "kind",
            "criteria",
            "sentence",
            "subject",
            "body",
            "status",
            "results",
            "blocked",
            "can_retry",
            "created_at",
            "queued_at",
            "finished_at",
        ]
        read_only_fields = ["status", "created_at", "queued_at", "finished_at"]

    def get_blocked(self, obj) -> str | None:
        if obj.status != Mailout.Status.SENDING:
            return None
        return blocked_reason() or obj.held_by or None

    def get_can_retry(self, obj) -> int:
        """How many of those who missed it can be tried again."""
        if obj.status != Mailout.Status.SENT:
            return 0
        return (
            obj.recipients.filter(
                status=MailoutRecipient.Status.FAILED, reason__in=CAN_BE_RETRIED
            )
            .exclude(email="")
            .count()
        )

    def get_results(self, obj) -> dict:
        return dict(
            obj.recipients.order_by().values_list("status").annotate(count=Count("pk"))
        )

    def validate_subject(self, value):
        if "\n" in value or "\r" in value:
            raise serializers.ValidationError(_("The subject must be one line."))
        return self._known_fill_ins(value)

    def validate_body(self, value):
        return self._known_fill_ins(value)

    @staticmethod
    def _known_fill_ins(value):
        if unknown := unknown_fill_ins(value):
            raise serializers.ValidationError(
                _("Unknown fill-in: %(name)s") % {"name": "{%s}" % unknown[0]}
            )
        return value


class AudienceRequestSerializer(serializers.Serializer):
    criteria = serializers.JSONField(default=dict)
    kind = serializers.ChoiceField(
        Mailout.Kind.choices, default=Mailout.Kind.INFORMATION
    )


class TestMailSerializer(serializers.Serializer):
    to = serializers.EmailField()
