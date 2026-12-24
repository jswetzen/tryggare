"""Reached without logging in: by whoever got a mailout, and by Lettermint."""

import json

from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView
from rest_framework import serializers
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from . import lettermint, optout


def _address_hash(token) -> str:
    address_hash = optout.read(token)
    if address_hash is None:
        raise Http404
    return address_hash


class OptOutSerializer(serializers.Serializer):
    opted_out = serializers.BooleanField()


class UnsubscribeView(APIView):
    """Behind the page. Reading changes nothing, since mail filters open links."""

    authentication_classes = []
    permission_classes = [AllowAny]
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
    secret = settings.LETTERMINT_WEBHOOK_SECRET
    if not secret:
        raise Http404
    signature = request.headers.get("X-Lettermint-Signature", "")
    if not lettermint.is_genuine(request.body, signature, secret):
        return HttpResponseForbidden()
    try:
        payload = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    if isinstance(payload, dict):
        lettermint.handle(payload)
    return HttpResponse(status=204)
