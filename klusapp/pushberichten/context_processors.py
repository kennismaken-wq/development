from django.conf import settings


def pushmeldingen(request):
    """basis.html laadt static/js/pushmelding.js alleen als dit aan staat:
    ingelogd en settings.PUSHMELDINGEN."""
    return {"pushmeldingen": settings.PUSHMELDINGEN and request.user.is_authenticated}
