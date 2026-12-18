"""De app (Vakwerk – HandigerAI) onthoudt bij welk bedrijf je hoort.

Wie de app voor het eerst opent, ziet het algemene inlogscherm van
HandigerAI. Zodra je een keer bent ingelogd, krijgt het toestel een cookie
die jaren blijft staan, ook na uitloggen. Vanaf dan is het inlogscherm in
de app dat van het bedrijf (zie context_processors.in_app)."""
from .context_processors import APP_KENMERK, BEDRIJF_COOKIE

TIEN_JAAR = 60 * 60 * 24 * 365 * 10


class BedrijfOnthoudenMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        antwoord = self.get_response(request)
        if (
            APP_KENMERK in request.META.get("HTTP_USER_AGENT", "")
            and getattr(request, "user", None) is not None
            and request.user.is_authenticated
            and BEDRIJF_COOKIE not in request.COOKIES
        ):
            antwoord.set_cookie(
                BEDRIJF_COOKIE, "1", max_age=TIEN_JAAR,
                secure=request.is_secure(), httponly=True, samesite="Lax",
            )
        return antwoord
