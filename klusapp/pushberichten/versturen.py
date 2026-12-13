"""Het eigenlijke versturen. Losse module, zodat de tests webpush kunnen
vervangen en er nooit echt iets naar Apple of Google gaat."""
import base64
import json
import logging

import requests
from cryptography.hazmat.primitives import serialization
from django.conf import settings
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush

from .models import Abonnement, AppToestel, Sleutelpaar

log = logging.getLogger(__name__)

EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"

def sleutelpaar():
    paar = Sleutelpaar.objects.first()
    if paar:
        return paar
    vapid = Vapid02()
    vapid.generate_keys()
    publiek = vapid.public_key.public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return Sleutelpaar.objects.create(
        prive_pem=vapid.private_pem().decode(),
        publiek=base64.urlsafe_b64encode(publiek).rstrip(b"=").decode(),
    )


def stuur(abonnement, titel, tekst, url="/", tag="", ttl=300):
    """Eén melding naar één toestel. Geeft False als het niet lukte. Heeft het
    toestel het abonnement opgezegd (404/410), dan gooien we het hier weg.

    `tag`: meldingen met dezelfde tag vervangen elkaar op de telefoon (één
    melding per klus, zoals WhatsApp per groep). `ttl`: hoe lang de
    pushdienst het bewaart als de telefoon uit staat."""
    paar = sleutelpaar()
    try:
        webpush(
            subscription_info={
                "endpoint": abonnement.endpoint,
                "keys": {"p256dh": abonnement.p256dh, "auth": abonnement.auth},
            },
            data=json.dumps({"titel": titel, "tekst": tekst, "url": url, "tag": tag}),
            vapid_private_key=Vapid02.from_pem(paar.prive_pem.encode()),
            vapid_claims={"sub": "mailto:klusapp@handigerai.nl"},
            ttl=ttl,
            # Een trage pushdienst mag de thread niet eindeloos vasthouden.
            timeout=10,
        )
        return True
    except WebPushException as fout:
        status = getattr(fout.response, "status_code", None)
        if status in (404, 410):
            abonnement.delete()
        else:
            log.warning("Pushmelding mislukt (%s): %s", status, fout)
        return False
    except Exception:  # netwerk weg, pushdienst onbereikbaar: niet de thread laten crashen
        log.exception("Pushmelding mislukt")
        return False


def stuur_app(toestel, titel, tekst, url="/", tag="", ttl=300):
    """Eén melding naar één telefoon met de app, via de pushdienst van Expo.
    Geeft False als het niet lukte. Meldt Expo dat de app er niet meer op
    staat (DeviceNotRegistered), dan gooien we het toestel weg.

    `tag` houdt meldingen per klus bij elkaar: op Android vervangen ze elkaar,
    op de iPhone worden ze gegroepeerd. Met KLUSAPP_EXPO_TOKEN in de .env
    (de beveiligde modus van Expo) gaat die token mee."""
    bericht = {
        "to": toestel.token,
        "title": titel,
        "body": tekst,
        "data": {"url": url},
        "ttl": ttl,
        "priority": "high",
        "sound": "default",
        "channelId": "standaard",
    }
    if tag:
        bericht["tag"] = tag
        bericht["threadId"] = tag
    koppen = {"Accept": "application/json", "Content-Type": "application/json"}
    if settings.EXPO_TOKEN:
        koppen["Authorization"] = f"Bearer {settings.EXPO_TOKEN}"
    try:
        antwoord = requests.post(EXPO_PUSH_URL, json=bericht, headers=koppen, timeout=10)
        ticket = antwoord.json().get("data") or {}
        if isinstance(ticket, list):
            ticket = ticket[0] if ticket else {}
        if ticket.get("status") == "ok":
            return True
        if (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
            toestel.delete()
        else:
            log.warning("App-melding mislukt (%s): %s", antwoord.status_code, ticket or antwoord.text[:200])
        return False
    except Exception:  # netwerk weg, Expo onbereikbaar: niet de thread laten crashen
        log.exception("App-melding mislukt")
        return False


def naar_medewerkers(medewerkers, titel, tekst, url="/", tag="", ttl=300):
    """Dezelfde melding naar alle toestellen van deze medewerkers: de website
    op het beginscherm (Web Push) én de app (Expo). Geeft het aantal
    toestellen waar hij heen ging."""
    verstuurd = 0
    for abonnement in Abonnement.objects.filter(medewerker__in=medewerkers):
        verstuurd += bool(stuur(abonnement, titel, tekst, url, tag=tag, ttl=ttl))
    for toestel in AppToestel.objects.filter(medewerker__in=medewerkers):
        verstuurd += bool(stuur_app(toestel, titel, tekst, url, tag=tag, ttl=ttl))
    return verstuurd
