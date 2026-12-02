"""Het eigenlijke versturen. Losse module, zodat de tests webpush kunnen
vervangen en er nooit echt iets naar Apple of Google gaat."""
import base64
import json
import logging

from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush

from .models import Abonnement, Sleutelpaar

log = logging.getLogger(__name__)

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
