"""Pushmeldingen naar de app op het beginscherm (Web Push).

Aan met settings.PUSHMELDINGEN. Wordt gebruikt voor de chat per klus.
"""
from django.conf import settings
from django.db import models


class Sleutelpaar(models.Model):
    """Het VAPID-sleutelpaar waarmee de server zich bij Apple en Google
    meldt. Wordt bij het eerste gebruik zelf aangemaakt (versturen.py), zodat
    er geen geheim in de repo of de .env hoeft. Er is er altijd maar één."""

    prive_pem = models.TextField()
    publiek = models.CharField(max_length=100)  # base64url, gaat naar de browser
    aangemaakt = models.DateTimeField(auto_now_add=True)


class Abonnement(models.Model):
    """Eén toestel dat meldingen wil ontvangen. Het endpoint is een adres bij
    de pushdienst van Apple of Google; p256dh en auth versleutelen de inhoud."""

    medewerker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="pushabonnementen"
    )
    endpoint = models.URLField(max_length=1000, unique=True)
    p256dh = models.CharField(max_length=200)
    auth = models.CharField(max_length=100)
    aangemaakt = models.DateTimeField(auto_now_add=True)
    # Niet meer in gebruik: hoorden bij de testmelding "een minuut na het
    # sluiten" (weggehaald dec. 2026). Blijven staan om een migratie te sparen.
    gesloten_om = models.DateTimeField(null=True, blank=True)
    geopend_om = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.medewerker} · {self.endpoint[:40]}…"


class AppToestel(models.Model):
    """Eén telefoon met de app uit de App Store of Google Play (klusapp-app/).
    Binnen de app werkt Web Push niet; de app meldt zich aan met een token van
    de pushdienst van Expo, en meldingen gaan via Expo naar Apple of Google.
    Zie versturen.stuur_app."""

    medewerker = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="apptoestellen"
    )
    token = models.CharField(max_length=200, unique=True)  # ExponentPushToken[…]
    platform = models.CharField(max_length=10, blank=True)  # ios / android
    aangemaakt = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "app-toestel"
        verbose_name_plural = "app-toestellen"

    def __str__(self):
        return f"{self.medewerker} · {self.platform or 'app'}"
