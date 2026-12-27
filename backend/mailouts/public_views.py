"""Reached without logging in: by whoever got a mailout, and by Lettermint."""

import json

from django.utils.translation import get_language
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView
from rest_framework import serializers, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import APIView

from accounts.proof_of_work import requires_proof_of_work

from . import invitations, lettermint, optout, signup


def _address_hash(token) -> str:
    address_hash = optout.read(token)
    if address_hash is None:
        raise Http404
    return address_hash


class InvitationSignupThrottle(AnonRateThrottle):
    scope = "invitation_signup"


class InvitationPageThrottle(AnonRateThrottle):
    """For pages many may open from one wifi."""

    scope = "invitation_page"


class OptOutSerializer(serializers.Serializer):
    opted_out = serializers.BooleanField()


class UnsubscribeView(APIView):
    """Behind the page. Reading changes nothing, since mail filters open links."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [InvitationPageThrottle]
    # In a form, a choice left out would read as "no" and sign the person up.
    parser_classes = [JSONParser]

    def get(self, request, token):
        return Response({"opted_out": optout.has_opted_out(_address_hash(token))})

    def post(self, request, token):
        address_hash = _address_hash(token)
        serializer = OptOutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        optout.set_opted_out(address_hash, serializer.validated_data["opted_out"])
        return Response(serializer.validated_data)


class SignupSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    email = serializers.EmailField()


class InvitationSignupView(APIView):
    """The page where anybody can agree to invitations, without registering."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if not invitations.offered():
            raise Http404

    def get_throttles(self):
        asking = self.request.method == "POST"
        return [InvitationSignupThrottle() if asking else InvitationPageThrottle()]

    def get(self, request):
        return Response(invitations.question(get_language() or "sv", website=True))

    @method_decorator(requires_proof_of_work)
    def post(self, request):
        serializer = SignupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not signup.ask_to_confirm(**serializer.validated_data):
            return Response(
                {"code": "not_sent"}, status=status.HTTP_503_SERVICE_UNAVAILABLE
            )
        # The same answer whether or not the address was already signed up.
        return Response({"sent": True}, status=status.HTTP_202_ACCEPTED)


class InvitationConfirmView(APIView):
    """A button on the page posts here: mail filters open links by themselves."""

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [InvitationPageThrottle]

    def post(self, request):
        if not signup.confirm(str(request.data.get("token", ""))):
            return Response({"code": "invalid"}, status=status.HTTP_410_GONE)
        return Response({"confirmed": True})


@method_decorator(csrf_exempt, name="dispatch")
class UnsubscribePage(TemplateView):
    """The link in the mail. A person gets the page; a mail program's own
    unsubscribe button posts to the same address (RFC 8058)."""

    template_name = "index.html"

    def post(self, request, token):
        optout.set_opted_out(_address_hash(token), True)
        return HttpResponse(status=200)


@csrf_exempt
@require_POST
def lettermint_webhook(request):
    secrets = lettermint.webhook_secrets()
    if not secrets:
        raise Http404
    signature = request.headers.get("X-Lettermint-Signature", "")
    if not any(lettermint.is_genuine(request.body, signature, s) for s in secrets):
        return HttpResponseForbidden()
    try:
        payload = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    if isinstance(payload, dict):
        lettermint.handle(payload)
    return HttpResponse(status=204)
