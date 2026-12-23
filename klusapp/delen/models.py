"""Foto's van een klus naar buiten brengen: een dossier voor de klant (een
link) of een post voor social media (beelden en een reel om zelf te plaatsen).

Niets gaat vanzelf de deur uit. Een publicatie is een concept tot de eigenaar
akkoord geeft, en elke wijziging daarna haalt dat akkoord weer weg: waar
akkoord op staat, is precies wat iemand heeft gezien (Maarten, 23-12-2026).
"""

import secrets
import uuid
from datetime import timedelta

from django.conf import settings
from django.db import models, transaction
from django.db.models.signals import post_delete
from django.dispatch import receiver
from django.urls import reverse
from django.utils import timezone


def nieuwe_sleutel():
    return secrets.token_urlsafe(24)


def reel_pad(instance, bestandsnaam):
    return f"reels/{uuid.uuid4().hex}.mp4"


class PublicatieQuerySet(models.QuerySet):
    def van_klus(self, klus):
        """Gemaakt bij deze klus, of vanuit Media met minstens één foto ervan."""
        met_foto = PublicatieFoto.objects.filter(bijlage__klus=klus).values("publicatie")
        return self.filter(models.Q(klus=klus) | models.Q(pk__in=met_foto))


class Publicatie(models.Model):
    class Soort(models.TextChoices):
        KLANT = "klant", "Dossier voor de klant"
        SOCIAL = "social", "Post voor social media"

    class ReelStand(models.TextChoices):
        GEEN = "", "Geen"
        BEZIG = "bezig", "Wordt gemaakt"
        KLAAR = "klaar", "Klaar"
        MISLUKT = "mislukt", "Mislukt"

    # Instagram neemt er 20 in één post; een dossier mag langer zijn.
    MAX_FOTOS = {Soort.KLANT: 60, Soort.SOCIAL: 20}
    MAX_FOTOS_REEL = 20
    # Het maken draait los van de site. Herstart de server halverwege, dan
    # meldt niemand zich meer; na deze tijd telt het als mislukt.
    REEL_MAX_DUUR = timedelta(minutes=10)

    # Leeg: gemaakt vanuit Media, met losse foto's of foto's van meer klussen.
    klus = models.ForeignKey(
        "klussen.Klus", null=True, blank=True, on_delete=models.CASCADE, related_name="publicaties"
    )
    soort = models.CharField(max_length=10, choices=Soort.choices, default=Soort.KLANT)
    titel = models.CharField(max_length=80, blank=True)
    tekst = models.TextField(max_length=2200, blank=True)
    # Het adres van het klantdossier. Niet te raden, en alleen geldig zolang
    # er akkoord op staat.
    sleutel = models.CharField(max_length=64, unique=True, default=nieuwe_sleutel, editable=False)
    akkoord_op = models.DateTimeField(null=True, blank=True)
    akkoord_door = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reel = models.FileField(upload_to=reel_pad, blank=True)
    reel_stand = models.CharField(max_length=10, choices=ReelStand.choices, blank=True, default="")
    reel_gestart = models.DateTimeField(null=True, blank=True)
    # Welke opdracht de laatste is: een oude die later klaar is, mag de reel
    # van een nieuwere versie niet overschrijven.
    reel_opdracht = models.CharField(max_length=32, blank=True, editable=False)
    gemaakt_door = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+"
    )
    gemaakt_op = models.DateTimeField(auto_now_add=True)

    objects = PublicatieQuerySet.as_manager()

    class Meta:
        verbose_name = "publicatie"
        verbose_name_plural = "publicaties"
        ordering = ["-gemaakt_op"]

    def __str__(self):
        return f"{self.get_soort_display()} van {self.herkomst}"

    def get_absolute_url(self):
        return reverse("publicatie", args=[self.pk])

    @property
    def herkomst(self):
        return self.klus.naam if self.klus else "Uit Media"

    @property
    def terug_url(self):
        return f"{self.klus.get_absolute_url()}#media" if self.klus else reverse("publicaties")

    @property
    def is_social(self):
        return self.soort == self.Soort.SOCIAL

    @property
    def akkoord(self):
        return self.akkoord_op is not None

    @property
    def max_fotos(self):
        return self.MAX_FOTOS[self.soort]

    @property
    def reel_nu(self):
        """De stand van de reel, waarbij een vastgelopen opdracht mislukt is."""
        if self.reel_stand == self.ReelStand.BEZIG and (
            not self.reel_gestart or timezone.now() - self.reel_gestart > self.REEL_MAX_DUUR
        ):
            return self.ReelStand.MISLUKT.value
        return self.reel_stand

    def gewijzigd(self):
        """Er is iets veranderd: akkoord en reel gelden niet meer."""
        maak_ongeldig(self.pk)
        self.refresh_from_db()


def _wis_na_commit(opslag, naam):
    if naam:
        transaction.on_commit(lambda: opslag.delete(naam))


def maak_ongeldig(pk):
    publicatie = Publicatie.objects.filter(pk=pk).first()
    if publicatie is None:
        return
    _wis_na_commit(publicatie.reel.storage, publicatie.reel.name)
    Publicatie.objects.filter(pk=pk).update(
        akkoord_op=None, akkoord_door=None, reel="", reel_stand="", reel_gestart=None, reel_opdracht=""
    )


class PublicatieFoto(models.Model):
    class Label(models.TextChoices):
        GEEN = "", "Geen"
        VOOR = "voor", "Voor"
        NA = "na", "Na"

    publicatie = models.ForeignKey(Publicatie, on_delete=models.CASCADE, related_name="fotos")
    # CASCADE: een foto die uit de klus is verwijderd, hoort ook niet meer bij
    # de klant of op Instagram te staan.
    bijlage = models.ForeignKey("klussen.Bijlage", on_delete=models.CASCADE, related_name="in_publicaties")
    volgorde = models.PositiveIntegerField(default=0)
    label = models.CharField(max_length=5, choices=Label.choices, blank=True, default="")
    tekst = models.CharField(max_length=120, blank=True)

    class Meta:
        verbose_name = "foto in publicatie"
        verbose_name_plural = "foto's in publicatie"
        ordering = ["volgorde", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["publicatie", "bijlage"], name="publicatie_foto_een_keer")
        ]

    def __str__(self):
        return f"Foto {self.volgorde + 1} in {self.publicatie_id}"


@receiver(post_delete, sender=PublicatieFoto)
def _foto_weg(sender, instance, **kwargs):
    """De reel kan de verwijderde foto nog bevatten, dus die moet ook weg."""
    maak_ongeldig(instance.publicatie_id)


@receiver(post_delete, sender=Publicatie)
def _reel_weg(sender, instance, **kwargs):
    _wis_na_commit(instance.reel.storage, instance.reel.name)
