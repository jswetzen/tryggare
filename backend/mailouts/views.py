"""The mailout API. The three steps of docs/roadmap/mailouts_prd.md:

who     GET/POST /api/mailouts/events/<event>/audience/, /api/mailout-filters/
what    /api/mailouts/ (drafts)
send    /api/mailouts/<id>/preview|test|send|stop|recipients/
"""

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils.translation import get_language
from django.utils.translation import gettext as _
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView

from checkins.audit import log_audit
from config.permissions import DjangoModelPermissionsWithView, model_permissions
from events.models import Event
from families.models import Attendee
from notifications import bulk
from registrations.swish import build_qr_data_url

from . import audience, invitations, optout, sending, signup
from .models import Mailout, SavedFilter
from .serializers import (
    AudienceRequestSerializer,
    MailoutSerializer,
    SavedFilterSerializer,
    TestMailSerializer,
)
from .text import FILL_INS


RECENT_FILTERS = 2


def _starting_points(event) -> dict:
    """The filters a new mailout can start from, each with its number of people:
    ready-made, saved, and the last used ones that are neither."""
    presets = audience.presets(event)
    saved = SavedFilterSerializer(
        event.saved_filters.select_related("event").order_by("-created_at"), many=True
    ).data
    # Without a sentence the filter is broken: listed, but it matches nobody.
    working = [s for s in saved if s["sentence"] is not None]

    recent = []
    taken = [f["criteria"] for f in [*presets, *working]]
    for mailout in (
        event.mailouts.filter(kind=Mailout.Kind.INFORMATION)
        .exclude(status=Mailout.Status.DRAFT)
        .order_by("-queued_at")
    ):
        try:
            criteria = audience.clean(event, mailout.criteria)
        except audience.BrokenFilter:
            continue
        if criteria in taken:
            continue
        taken.append(criteria)
        recent.append(
            {
                "id": str(mailout.pk),
                "name": audience.short_name(event, criteria),
                "criteria": criteria,
                "used_at": mailout.queued_at,
            }
        )
        if len(recent) == RECENT_FILTERS:
            break

    counted = [*presets, *working, *recent]
    counts = audience.count_people(event, [f["criteria"] for f in counted])
    for entry, count in zip(counted, counts, strict=True):
        entry["people"] = count
    return {"presets": presets, "saved": saved, "recent": recent}


def _audience_payload(event, criteria, kind) -> tuple[dict, audience.Audience]:
    try:
        found = audience.audience(event, criteria, kind)
        sentence = (
            audience.invitation_sentence(event)
            if kind == Mailout.Kind.INVITATION
            else audience.sentence(event, criteria)
        )
    except audience.BrokenFilter as exc:
        raise ValidationError({"criteria": [str(exc)]}) from exc
    listed = [*found.reachable, *found.unreachable]
    names = {
        a.pk: str(a)
        for a in Attendee.objects.filter(
            pk__in={pk for r in listed for pk in r.attendee_ids}
        )
    }

    def rows(entries):
        return [
            {
                "name": r.name,
                "family": r.family_name,
                "email": r.email,
                "opted_out": r.opted_out,
                "people": sorted(names[pk] for pk in r.attendee_ids),
            }
            for r in entries
        ]

    return {
        "sentence": sentence,
        "people": found.people,
        "addresses": len(found.reachable),
        "reachable": rows(found.reachable),
        "unreachable": rows(found.unreachable),
        "token": found.token,
    }, found


class TestMailThrottle(UserRateThrottle):
    """A test can go to any address, so it must not become a way to mail many."""

    scope = "mailout_test"


class AudienceView(APIView):
    """GET: the filter's fields and starting points for this event. POST: who a filter matches.

    POST reads, but lists names and addresses, so it needs the right to make a
    mailout (the verb's normal mapping).
    """

    permission_classes = [model_permissions(Mailout)]

    def get(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        return Response(
            {
                "fields": audience.describe_fields(event),
                **_starting_points(event),
                "fill_ins": FILL_INS,
                "blocked": bulk.blocked_reason(),
                "information_closed": sending.information_closed(event),
            }
        )

    def post(self, request, event_id):
        event = get_object_or_404(Event, pk=event_id)
        serializer = AudienceRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payload, _found = _audience_payload(
            event,
            serializer.validated_data["criteria"],
            serializer.validated_data["kind"],
        )
        return Response(payload)


class SavedFilterViewSet(viewsets.ModelViewSet):
    queryset = SavedFilter.objects.select_related("event")
    serializer_class = SavedFilterSerializer
    permission_classes = [DjangoModelPermissionsWithView]
    filterset_fields = ["event"]

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


def _language() -> str:
    return (get_language() or "sv")[:2]


class MailoutViewSet(viewsets.ModelViewSet):
    queryset = Mailout.objects.select_related("event")
    serializer_class = MailoutSerializer
    permission_classes = [DjangoModelPermissionsWithView]
    filterset_fields = ["event", "status"]

    def _require_draft(self, mailout):
        """Locks the row, so that saving cannot turn a mailout somebody just
        sent back into a draft. Call inside a transaction."""
        locked = Mailout.objects.select_for_update().get(pk=mailout.pk)
        if locked.status != Mailout.Status.DRAFT:
            raise ValidationError(
                {"detail": _("The mailout has been sent and cannot be changed.")}
            )

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, language=_language())

    @transaction.atomic
    def perform_update(self, serializer):
        self._require_draft(serializer.instance)
        serializer.save(language=_language())

    @transaction.atomic
    def perform_destroy(self, instance):
        # The record of who was told what stays.
        self._require_draft(instance)
        instance.delete()

    @action(detail=False, methods=["get"], url_path="signup-page")
    def signup_page(self, request):
        """The link to share with people who want invitations, and its QR code."""
        if not invitations.offered():
            return Response({"url": None, "qr": None})
        return Response({"url": signup.page(), "qr": build_qr_data_url(signup.page())})

    @action(detail=True, methods=["post"])
    def preview(self, request, pk=None):
        """The audience, and the mail as one of them would get it: the one at
        the address in ``to`` if it is still among them, else the first."""
        mailout = self.get_object()
        payload, found = _audience_payload(
            mailout.event, mailout.criteria, mailout.kind
        )
        example = None
        if found.reachable:
            to = request.data.get("to")
            shown = next(
                (r for r in found.reachable if r.email == to), found.reachable[0]
            )
            subject, body = sending.filled_in(
                mailout, shown.name, optout.example_link()
            )
            example = {"to": shown.email, "subject": subject, "body": body}
        return Response(
            {
                **payload,
                "token": sending.approval(mailout, found),
                "example": example,
                "blocked": bulk.blocked_reason(),
                "hours": bulk.hours_to_send(
                    sending.waiting_mails() + len(found.reachable)
                ),
            }
        )

    @action(detail=True, methods=["post"], throttle_classes=[TestMailThrottle])
    def test(self, request, pk=None):
        """One mail, to an address staff type: staff accounts have none."""
        mailout = self.get_object()
        serializer = TestMailSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if reason := bulk.blocked_reason():
            return self._refuse(reason)
        to = serializer.validated_data["to"]
        if optout.opted_out([to]):
            return self._refuse("opted_out")
        link = optout.link(to)
        subject, body = sending.filled_in(
            mailout, request.user.name or request.user.username, link
        )
        try:
            with bulk.BulkSender() as sender:
                sender.send(to, subject, body, unsubscribe=link)
        except bulk.Captured:
            return Response({"sent": False, "captured": True})
        except (
            bulk.NotSentYet,
            bulk.RecipientLater,
            bulk.Refused,
            bulk.OutcomeUnknown,
        ):
            return Response({"code": "failed"}, status=status.HTTP_502_BAD_GATEWAY)
        # Enough to see misuse, without keeping an address erasure would miss.
        masked = f"{to[0]}***@{to.rpartition('@')[2]}"
        self._log(request, "mailout_test_sent", mailout, {"to": masked})
        return Response({"sent": True})

    @action(detail=True, methods=["post"])
    def send(self, request, pk=None):
        mailout = self.get_object()
        try:
            mailout = sending.start(
                mailout.pk, token=request.data.get("token"), user=request.user
            )
        except audience.BrokenFilter as exc:
            raise ValidationError({"criteria": [str(exc)]}) from exc
        except sending.CannotSend as exc:
            return self._refuse(exc.code)
        data = self.get_serializer(mailout).data
        self._log(
            request,
            "mailout_sent",
            mailout,
            {"kind": mailout.kind, "results": data["results"]},
        )
        return Response(data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def retry(self, request, pk=None):
        """Again to those who certainly did not get it, and nobody else."""
        try:
            mailout = sending.retry(self.get_object().pk)
        except sending.CannotSend as exc:
            return self._refuse(exc.code)
        data = self.get_serializer(mailout).data
        self._log(request, "mailout_retried", mailout, {"results": data["results"]})
        return Response(data, status=status.HTTP_202_ACCEPTED)

    @action(detail=True, methods=["post"])
    def stop(self, request, pk=None):
        mailout = sending.stop(self.get_object().pk)
        self._log(request, "mailout_stopped", mailout)
        return Response(self.get_serializer(mailout).data)

    @action(detail=True, methods=["get"])
    def recipients(self, request, pk=None):
        """Name, address and result, for everyone the mailout was for."""
        return Response(
            [
                {
                    "name": r.name,
                    "family": (r.family.last_name if r.family else "") or "",
                    "email": r.email,
                    "status": r.status,
                    "reason": r.get_reason_display(),
                }
                for r in self.get_object().recipients.select_related("family")
            ]
        )

    @staticmethod
    def _refuse(code):
        return Response({"code": code}, status=status.HTTP_409_CONFLICT)

    @staticmethod
    def _log(request, action, mailout, details=None):
        log_audit(
            request,
            action=action,
            entity_type="Mailout",
            entity_id=str(mailout.pk),
            details={"event": str(mailout.event_id), **(details or {})},
        )
