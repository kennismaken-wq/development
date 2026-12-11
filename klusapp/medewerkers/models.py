import uuid

from django.conf import settings
from django.contrib.auth.models import AbstractUser, UserManager
from django.core.validators import RegexValidator
from django.db import models


# Alle Nederlandse rijbewijscategorieën, per soort voertuig. De volgorde is
# die van het rijbewijs zelf; zo worden ze ook opgeslagen en getoond.
RIJBEWIJS_GROEPEN = [
    ("Bromfiets en motor", ["AM", "A1", "A2", "A"]),
    ("Auto", ["B", "BE"]),
    ("Vrachtwagen", ["C1", "C1E", "C", "CE"]),
    ("Bus", ["D1", "D1E", "D", "DE"]),
    ("Trekker", ["T"]),
]
RIJBEWIJS_VOLGORDE = [code for _, codes in RIJBEWIJS_GROEPEN for code in codes]


# Alleen #RRGGBB: de kleur gaat zo een style-attribuut in. Een kleurkiezer in
# de browser levert altijd die vorm, maar de server nam alles van 7 tekens
# aan (stresstest 03-10-2026, B9).
hexkleur = RegexValidator(r"^#[0-9A-Fa-f]{6}$", "Kies een kleur als #RRGGBB, bijvoorbeeld #5f7d12.")


WEEKDAGEN = ["ma", "di", "wo", "do", "vr", "za", "zo"]


def standaard_werkdagen():
    """Maandag tot en met vrijdag. Een functie en geen lijst als default: een
    veranderlijke default wordt anders door alle medewerkers gedeeld."""
    return [0, 1, 2, 3, 4]


def profielfoto_pad(instance, bestandsnaam):
    """Eigen bestandsnaam: telefoons leveren allemaal IMG_0001.jpg aan."""
    return f"profielfotos/{uuid.uuid4().hex}.jpg"


class ZichtbareMedewerkers(UserManager):
    """`Medewerker.objects`: iedereen behalve verborgen beheeraccounts. Zo
    staat het HandigerAI-account in geen enkele lijst, telling of rooster,
    zonder dat elke query daar zelf aan hoeft te denken."""

    def get_queryset(self):
        return super().get_queryset().filter(verborgen=False)


class Medewerker(AbstractUser):
    """Iedereen die inlogt. De rol bepaalt wat je ziet.

    Eigenaar ziet alles; een medewerker ziet alleen zijn eigen uren, maar wel
    het volledige klusdossier.
    """

    class Rol(models.TextChoices):
        MEDEWERKER = "medewerker", "Medewerker"
        EIGENAAR = "eigenaar", "Eigenaar"

    # Wat de eigenaar bij "Rol" kiest (Maarten, 10-12-2026). Instapper en
    # Legend zijn geen eigen rechten: een instapper is een medewerker zonder
    # vaste werkdagen, een Legend een oud-medewerker (uit dienst, kan niet
    # inloggen). Zo blijven de rechten bij `rol` en klopt Ons team vanzelf
    # (team.views.team leidt de groepen op dezelfde manier af).
    class Soort(models.TextChoices):
        EIGENAAR = "eigenaar", "Eigenaar"
        MEDEWERKER = "medewerker", "Medewerker"
        INSTAPPER = "instapper", "Instapper"
        LEGEND = "legend", "Legend"

    rol = models.CharField(max_length=20, choices=Rol.choices, default=Rol.MEDEWERKER)
    # Wat iemand doet, niet wat hij mag. "Voorman", "hovenier", "leerling" —
    # staat naast zijn naam in het klusdossier. De rol hierboven bepaalt de
    # rechten; dit veld bepaalt niets en is puur ter herkenning.
    functie = models.CharField(max_length=60, blank=True)

    # Eén verkleinde versie, geen origineel: zie klussen/afbeeldingen.py. Een
    # pasfoto van 400px is ruim genoeg voor een rondje van 40 en voor de kop
    # van het profielscherm.
    profielfoto = models.ImageField(upload_to=profielfoto_pad, blank=True)

    # ── contact ───────────────────────────────────────────────────────────
    telefoon = models.CharField("mobiel nummer", max_length=20, blank=True)
    adres = models.CharField(max_length=120, blank=True)
    postcode = models.CharField(max_length=10, blank=True)
    woonplaats = models.CharField(max_length=80, blank=True)

    # Bij wie je belt als er op een klus iets gebeurt. In dit werk wordt met
    # machines gewerkt; dan wil je niet gaan zoeken.
    noodcontact_naam = models.CharField(max_length=80, blank=True)
    noodcontact_relatie = models.CharField(
        max_length=40, blank=True, help_text="Bijvoorbeeld partner, moeder, broer."
    )
    noodcontact_telefoon = models.CharField(max_length=20, blank=True)

    # Waar de wekelijkse back-up van uren en aanwezigheid heen gaat
    # (uren/backup.py). Alleen een eigenaar ziet en zet dit, op Mijn profiel.
    # Los van `email`: dat is het adres voor "wachtwoord vergeten", en de
    # back-up wil Maarten misschien juist in een gedeelde administratiebox.
    backup_email = models.EmailField("back-up naar", blank=True)

    # ── rijbewijs ─────────────────────────────────────────────────────────
    # Bepaalt wie met de bus, de kipper of de aanhanger met de minigraver weg
    # mag. Een lijst categorieën uit RIJBEWIJS_GROEPEN, zoals ["B", "BE", "C"];
    # BE is dus gewoon een categorie en geen los vinkje meer (29-09-2026).
    # Certificaten die verlopen houden we er bewust buiten. Een JSON-lijst en
    # geen ArrayField: dat werkt alleen op Postgres, en lokaal is het SQLite.
    rijbewijzen = models.JSONField(default=list, blank=True)
    kleur = models.CharField(
        max_length=7,
        blank=True,
        validators=[hexkleur],
        help_text="Hexkleur waarmee deze medewerker in het planbord wordt getoond.",
    )
    # De dagen waarop iemand standaard werkt, als weekdagnummers (0 = maandag).
    # De werkplanning zet hem op die dagen vanzelf op aanwezig, zoals Maarten
    # in zijn Excel aan het begin van het jaar iedereen groen maakte; alleen
    # wat daarvan afwijkt wordt als Aanwezigheid opgeslagen. Een lege lijst is
    # een oproep- of seizoenskracht: die staat alleen op dagen die je zelf zet.
    vaste_werkdagen = models.JSONField(default=standaard_werkdagen, blank=True)
    # Voor Ons team: daar ziet het team je verjaardag (dag en maand, niet het
    # jaar). Invullen doet de eigenaar of jijzelf op je profiel.
    geboortedatum = models.DateField(null=True, blank=True)
    in_dienst_sinds = models.DateField(null=True, blank=True)
    uit_dienst_sinds = models.DateField(
        null=True,
        blank=True,
        help_text="Ingevuld als iemand uit dienst is. Uren en foto's blijven bewaard.",
    )

    # Mag in het account van een medewerker kijken (Maarten, 11-12-2026:
    # "alleen mijn account en die van Pieter"). Alleen samen met de rol
    # eigenaar; zie kan_meekijken. Niet in de app zelf aan te zetten, zodat
    # een eigenaar zichzelf dit recht niet kan geven: via /beheer/ of
    # `manage.py meekijken`.
    mag_meekijken = models.BooleanField(default=False)

    # HandigerAI's eigen account om mee te kijken (manage.py maak_beheerder).
    # Kan inloggen en ziet alles als eigenaar, maar staat nergens in de app.
    verborgen = models.BooleanField(default=False, editable=False)

    # `alle` is de standaard: inloggen, wachtwoord vergeten en /beheer/ moeten
    # het verborgen account wel kunnen vinden. Al het andere gebruikt objects.
    alle = UserManager()
    objects = ZichtbareMedewerkers()

    class Meta:
        verbose_name = "medewerker"
        verbose_name_plural = "medewerkers"
        ordering = ["first_name", "last_name", "username"]
        default_manager_name = "alle"

    def __str__(self):
        return self.naam

    @property
    def naam(self):
        volledig = f"{self.first_name} {self.last_name}".strip()
        return volledig or self.username

    @property
    def initialen(self):
        """Twee letters voor het rondje op het planbord."""
        letters = [deel[0] for deel in (self.first_name, self.last_name) if deel]
        return "".join(letters).upper() or self.username[:2].upper()

    def save(self, *args, **kwargs):
        # TIJDELIJK — september 2026. Er is nog geen superuser aangemaakt, dus
        # zonder dit komt niemand in /beheer/. Een eigenaar krijgt daarom
        # voorlopig toegang tot het Django-beheerscherm. Zodra er een eigen
        # beheeraccount is, moet dit eruit en hangt /beheer/ weer aan een
        # aparte rol; zie de gesprekken over de rol "systeembeheerder".
        # Op degroenem.handigerai.nl staat TESTFUNCTIES uit, en dan geldt
        # dit niet: daar komt alleen een superuser in /beheer/.
        eigenaar_beheert = self.rol == self.Rol.EIGENAAR and settings.TESTFUNCTIES
        self.is_staff = eigenaar_beheert or self.is_superuser
        super().save(*args, **kwargs)

    def vergrendel(self):
        """Binnen een transactie: andere aanvragen die dit ook aanroepen voor
        dezelfde medewerker, wachten tot deze klaar is. Voor "kijk of het er
        al staat, en zo niet: opslaan" — zonder dit zagen vijf keer tegelijk
        verstuurde uren (dubbel tikken bij slecht bereik) elk nog niets, en
        stonden er vijf dezelfde blokken (stresstest 03-10-2026, B16). Werkt
        op Postgres; SQLite laat sowieso maar één schrijver tegelijk toe."""
        Medewerker.alle.select_for_update().filter(pk=self.pk).first()

    @property
    def rijbewijzen_tekst(self):
        """Voor de persoonskaart: "B, BE, C", of "Geen"."""
        return ", ".join(self.rijbewijzen) or "Geen"

    @property
    def soort(self):
        """Eigenaar, medewerker, instapper of Legend; zie Medewerker.Soort."""
        if self.uit_dienst_sinds or not self.is_active:
            return self.Soort.LEGEND
        if self.rol == self.Rol.EIGENAAR:
            return self.Soort.EIGENAAR
        if not self.vaste_werkdagen:
            return self.Soort.INSTAPPER
        return self.Soort.MEDEWERKER

    def get_soort_display(self):
        return self.Soort(self.soort).label

    @property
    def is_eigenaar(self):
        return self.rol == self.Rol.EIGENAAR

    @property
    def kan_meekijken(self):
        return self.is_eigenaar and self.mag_meekijken and self.is_active


class Meekijkmoment(models.Model):
    """Wie wanneer in wiens account keek (medewerkers.views.wissel_naar).
    Alles wat je daar doet, staat op naam van de medewerker; dit logboek
    laat zien dat het eigenlijk de eigenaar was. Te zien in /beheer/."""

    eigenaar = models.ForeignKey(Medewerker, on_delete=models.CASCADE, related_name="meegekeken")
    medewerker = models.ForeignKey(Medewerker, on_delete=models.CASCADE, related_name="bekeken_door")
    begonnen = models.DateTimeField(auto_now_add=True)
    gestopt = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "meekijkmoment"
        verbose_name_plural = "meekijkmomenten"
        ordering = ["-begonnen"]

    def __str__(self):
        return f"{self.eigenaar} in het account van {self.medewerker}"


class Poging(models.Model):
    """Een mislukte inlogpoging of een "wachtwoord vergeten"-aanvraag, voor
    de rem in medewerkers/rem.py. In de database en niet in de cache: die is
    per gunicorn-worker, en dan telt elke worker zijn eigen pogingen.
    Rijen ouder dan een dag ruimt rem.py zelf op."""

    class Soort(models.TextChoices):
        INLOGGEN = "inloggen", "Mislukt inloggen"
        RESET = "reset", "Wachtwoord vergeten"

    soort = models.CharField(max_length=20, choices=Soort.choices)
    # gebruikersnaam of e-mailadres, in kleine letters
    sleutel = models.CharField(max_length=254)
    ip = models.GenericIPAddressField(null=True, blank=True)
    tijdstip = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "poging"
        verbose_name_plural = "pogingen"
        indexes = [models.Index(fields=["soort", "sleutel", "tijdstip"])]
