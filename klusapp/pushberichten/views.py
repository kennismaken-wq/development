"""Meldingen aanzetten op een toestel. Alles geeft 404 als
settings.PUSHMELDINGEN uit staat."""
import json

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import versturen
from .models import Abonnement


def _alleen_als_aan():
    if not settings.PUSHMELDINGEN:
        raise Http404


@login_required
@require_GET
def sleutel(request):
    _alleen_als_aan()
    return JsonResponse({"sleutel": versturen.sleutelpaar().publiek})


@login_required
@require_POST
def aanmelden(request):
    _alleen_als_aan()
    try:
        data = json.loads(request.body)
        endpoint = data["endpoint"]
        p256dh = data["keys"]["p256dh"]
        auth = data["keys"]["auth"]
    except (ValueError, KeyError, TypeError):
        return HttpResponseBadRequest("Onbekend abonnement")
    if not isinstance(endpoint, str) or not endpoint.startswith("https://"):
        return HttpResponseBadRequest("Onbekend abonnement")
    Abonnement.objects.update_or_create(
        endpoint=endpoint,
        defaults={"medewerker": request.user, "p256dh": p256dh, "auth": auth},
    )
    return HttpResponse(status=204)
