"""Het klantbestand (fase 2): wie de opdrachtgever is en hoe je hem bereikt.

Een klant is de opdrachtgever van een of meer klussen. De koppeling loopt via
de naam die al op elke klus stond (Klus.opdrachtgever): dezelfde naam is
dezelfde klant, ongeacht hoofdletters en spaties. Zo hoeft het klusformulier
niet te veranderen en kreeg elke bestaande klus bij de migratie vanzelf zijn
klant. Zie Klus.save() en klussen/opdrachtgevers.py.

Het adres hier is het factuuradres. Waar het werk is, staat op de klus: een
VvE heeft één naam en veel terreinen.

De afspraak (op uren of vaste prijs, wanneer factureren) staat per klus, niet
hier: wie eerst laat aanleggen en daarna onderhoud neemt, heeft er twee.
"""
from django.db import models
from django.urls import reverse


def sleutel_van(naam):
    """Vergelijken zonder op spelling te struikelen: "Fam. Vermeer" en
    "fam.  vermeer " zijn dezelfde klant. Zelfde regel als
    klussen.opdrachtgevers._sleutel."""
    return " ".join((naam or "").split()).casefold()


class Klant(models.Model):
    naam = models.CharField(max_length=120)
    # De naam zoals we hem vergelijken; uniek, zodat er nooit twee klanten
    # met dezelfde naam ontstaan als twee klussen tegelijk worden opgeslagen.
    sleutel = models.CharField(max_length=120, unique=True, editable=False)
    contactpersoon = models.CharField(max_length=120, blank=True)
    email = models.EmailField("e-mail", blank=True)
    telefoon = models.CharField(max_length=30, blank=True)
    adres = models.CharField("factuuradres", max_length=200, blank=True)
    postcode = models.CharField(max_length=10, blank=True)
    plaats = models.CharField(max_length=80, blank=True)
    notitie = models.TextField(blank=True)
    aangemaakt_op = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "klant"
        verbose_name_plural = "klanten"
        ordering = ["sleutel"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._naam_bij_laden = self.naam

    def __str__(self):
        return self.naam

    def get_absolute_url(self):
        return reverse("klant_detail", args=[self.pk])

    def save(self, *args, **kwargs):
        self.naam = " ".join(self.naam.split())
        self.sleutel = sleutel_van(self.naam)
        super().save(*args, **kwargs)
        # Heet de klant anders, dan heten zijn klussen dat ook: de naam op de
        # klus is wat overal in beeld staat (dossier, export, zoeken).
        if self.pk and self._naam_bij_laden != self.naam:
            self.klussen.exclude(opdrachtgever=self.naam).update(opdrachtgever=self.naam)
        self._naam_bij_laden = self.naam

    @classmethod
    def voor_naam(cls, naam):
        """De klant met deze naam; bestaat hij nog niet, dan wordt hij
        gemaakt. Geeft None bij een lege naam."""
        sleutel = sleutel_van(naam)
        if not sleutel:
            return None
        klant, _ = cls.objects.get_or_create(sleutel=sleutel, defaults={"naam": " ".join(naam.split())})
        return klant
