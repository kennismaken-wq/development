from django.conf import settings


def pushmeldingen(request):
    """basis.html laadt static/js/pushmelding.js alleen als dit aan staat:
    ingelogd en settings.PUSHMELDINGEN."""
    return {"pushmeldingen": settings.PUSHMELDINGEN and request.user.is_authenticated}


# De app uit de App Store en Google Play (klusapp-app/) zet dit achter het
# user-agent van zijn WebView.
APP_KENMERK = "DeGroeneMApp/"
# Gezet zodra iemand in de app is ingelogd (middleware.BedrijfOnthoudenMiddleware).
BEDRIJF_COOKIE = "vakwerk_bedrijf"


def in_app(request):
    """Wordt de site geopend in de app? Dan geen installeerbalk en geen Web
    Push (dat werkt niet in een app), maar de koppeling met de app
    (static/js/app-brug.js). In de browser verandert er niets.

    vakwerk_algemeen: het algemene HandigerAI-inlogscherm van de app. Alleen
    zolang dit toestel nog nooit is ingelogd; daarna is ook het inlogscherm
    dat van het bedrijf."""
    app = APP_KENMERK in request.META.get("HTTP_USER_AGENT", "")
    ingelogd = getattr(request, "user", None) is not None and request.user.is_authenticated
    return {
        "in_app": app,
        "vakwerk_algemeen": app and not ingelogd and BEDRIJF_COOKIE not in request.COOKIES,
    }
