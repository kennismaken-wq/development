"""Meldingen aanzetten op een toestel. Alles geeft 404 als
settings.PUSHMELDINGEN uit staat."""
import json
import re

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, HttpResponseBadRequest, JsonResponse
from django.views.decorators.http import require_GET, require_POST

from . import versturen
from .models import Abonnement, AppToestel

# Zo ziet een token van de pushdienst van Expo eruit.
EXPO_TOKEN_VORM = re.compile(r"^Expo(nent)?PushToken\[[A-Za-z0-9_-]{10,100}\]$")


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
    if "gewisseld_van" in request.session:
        # De eigenaar kijkt mee (medewerkers.views.wissel_naar). Dit is zijn
        # toestel: anders kreeg hij voortaan de meldingen van de medewerker.
        return HttpResponse(status=204)
    Abonnement.objects.update_or_create(
        endpoint=endpoint,
        defaults={"medewerker": request.user, "p256dh": p256dh, "auth": auth},
    )
    return HttpResponse(status=204)


@login_required
@require_POST
def app_aanmelden(request):
    """De app (klusapp-app/) meldt zijn telefoon aan voor meldingen. De
    pagina in de app haalt het token bij de app op (static/js/app-brug.js)
    en stuurt het hierheen, met de sessie van wie er ingelogd is. Logt
    iemand anders in op dezelfde telefoon, dan gaat het toestel naar die."""
    _alleen_als_aan()
    try:
        data = json.loads(request.body)
        token = data["token"]
        platform = data.get("platform", "")
    except (ValueError, KeyError, TypeError, AttributeError):
        return HttpResponseBadRequest("Onbekend toestel")
    if not isinstance(token, str) or not EXPO_TOKEN_VORM.match(token):
        return HttpResponseBadRequest("Onbekend toestel")
    if platform not in ("ios", "android"):
        platform = ""
    if "gewisseld_van" in request.session:
        # De eigenaar kijkt mee; zie aanmelden hierboven.
        return HttpResponse(status=204)
    AppToestel.objects.update_or_create(
        token=token, defaults={"medewerker": request.user, "platform": platform}
    )
    return HttpResponse(status=204)
