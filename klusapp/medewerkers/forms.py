from datetime import date
from django import forms
from django.utils import timezone
from django.contrib.auth.forms import AuthenticationForm, PasswordResetForm, SetPasswordForm
from django.contrib.auth.password_validation import validate_password
from django.core.files.uploadedfile import UploadedFile
from django.utils.safestring import mark_safe

from . import profielfotos, rem
from .versie import VersieMixin
from .models import RIJBEWIJS_GROEPEN, RIJBEWIJS_VOLGORDE, WEEKDAGEN, Medewerker


class ProfielfotoMixin:
    """Een geüploade pasfoto verkleind opslaan in plaats van het origineel.

    Zelfde behandeling als klusfoto's: rechtop, naar JPEG, EXIF eraf. Zonder
    dit belandt een foto van acht megabyte ongewijzigd op de server, inclusief
    de GPS-coördinaten van waar hij genomen is.
    """

    def clean_profielfoto(self):
        foto = self.cleaned_data.get("profielfoto")
        # Alleen een echte upload verwerken. Staat er al een foto, dan geeft
        # Django het bestaande bestand terug — dat heeft ook een .file, dus
        # daarop controleren betekent bij elke keer opslaan opnieuw verkleinen
        # en hernoemen.
        if not isinstance(foto, UploadedFile):
            return foto
        try:
            verkleind = profielfotos.verkleind(foto)
        except profielfotos.BestandNietLeesbaar as oorzaak:
            raise forms.ValidationError(str(oorzaak)) from oorzaak
        verkleind.name = "profielfoto.jpg"
        return verkleind

# Wat Django afkeurt, in gewone taal. Deze vier punten horen bij de
# validators in config/settings.py (AUTH_PASSWORD_VALIDATORS); verandert daar
# iets, verander het hier ook. Ze staan bij het invulveld zelf, want een eis
# die je pas leest nadat je hem overtreedt is geen hulp.
WACHTWOORD_EISEN = mark_safe(
    "<ul class='eisen'>"
    "<li>Minstens 8 tekens</li>"
    "<li>Niet alleen cijfers</li>"
    "<li>Geen veelgebruikt wachtwoord, zoals <em>welkom123</em> of <em>wachtwoord</em></li>"
    "<li>Niet te veel lijken op de naam of gebruikersnaam</li>"
    "</ul>"
)


def beginkleur(formulier):
    """Een kleurkiezer kan niet leeg zijn; zonder beginwaarde toont de browser
    zwart. Wie nog nooit een kleur koos, heeft wél een kleur: die rekent de
    app uit voor zijn rondje (uren.kalender.medewerker_kleur_van). Die tonen
    we dan ook, en niet een vaste blauwe — anders staat er een andere kleur
    dan je ziet, en wordt je kleur bij de eerste keer opslaan ongemerkt
    blauw. Een nieuwe medewerker (nog geen pk) krijgt wel het vaste blauw."""
    from uren.kalender import medewerker_kleur_van

    if not formulier.initial.get("kleur"):
        persoon = formulier.instance
        formulier.initial["kleur"] = medewerker_kleur_van(persoon) if persoon.pk else "#5B8FA8"


class RijbewijzenWidget(forms.CheckboxSelectMultiple):
    """Vinkjes als pillen, per groep op een rij; zie
    medewerkers/templates/medewerkers/widgets/rijbewijzen.html."""

    template_name = "medewerkers/widgets/rijbewijzen.html"


class RijbewijzenMixin(forms.Form):
    """Rijbewijscategorieën: aanvinken wat je hebt, meerdere tegelijk."""

    rijbewijzen = forms.MultipleChoiceField(
        label="Categorieën",
        required=False,
        choices=[(groep, [(code, code) for code in codes]) for groep, codes in RIJBEWIJS_GROEPEN],
        widget=RijbewijzenWidget,
    )

    def clean_rijbewijzen(self):
        # altijd in de volgorde van het rijbewijs, hoe je ze ook aanvinkt
        gekozen = set(self.cleaned_data["rijbewijzen"])
        return [code for code in RIJBEWIJS_VOLGORDE if code in gekozen]


class WerkdagenWidget(forms.CheckboxSelectMultiple):
    """Ma t/m zo als pillen op één rij; zie
    medewerkers/templates/medewerkers/widgets/werkdagen.html."""

    template_name = "medewerkers/widgets/werkdagen.html"


def _geboortedatum_controleren(formulier):
    """Een tikfout (1850, of een datum in de toekomst) staat anders als
    verjaardag bij iedereen in beeld (stresstest 17-11-2026)."""
    datum = formulier.cleaned_data.get("geboortedatum")
    if datum and not (date(1920, 1, 1) <= datum <= timezone.localdate()):
        raise forms.ValidationError("Dit lijkt geen geboortedatum. Kijk het jaar even na.")
    return datum


class MedewerkerForm(VersieMixin, RijbewijzenMixin, ProfielfotoMixin, forms.ModelForm):
    """Een medewerker aanmaken of bijwerken. Alleen de eigenaar komt hier.

    Bewust weinig velden: alles wat met rechten en systeembeheer te maken
    heeft blijft in het Django-beheerscherm. Hier staat wat Maarten over
    zijn mensen moet kunnen vastleggen.
    """

    class Meta:
        model = Medewerker
        fields = [
            "profielfoto",
            "first_name", "last_name", "username", "functie", "geboortedatum",
            "telefoon", "email", "adres", "postcode", "woonplaats",
            "noodcontact_naam", "noodcontact_relatie", "noodcontact_telefoon",
            "rijbewijzen",
            "kleur", "vaste_werkdagen", "in_dienst_sinds", "uit_dienst_sinds",
        ]
        widgets = {
            # format="%Y-%m-%d" is verplicht bij type="date": zonder dat rendert
            # Django een bestaande datum in het Nederlandse formaat en toont de
            # browser een leeg veld.
            "in_dienst_sinds": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "uit_dienst_sinds": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "geboortedatum": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "kleur": forms.TextInput(attrs={"type": "color"}),
            # inputmode/type zorgen dat een telefoon meteen het juiste
            # toetsenbord opent
            "telefoon": forms.TextInput(attrs={"type": "tel", "inputmode": "tel", "autocomplete": "mobile tel"}),
            "noodcontact_telefoon": forms.TextInput(attrs={"type": "tel", "inputmode": "tel"}),
            "email": forms.EmailInput(attrs={"inputmode": "email", "autocomplete": "email"}),
            "postcode": forms.TextInput(attrs={"autocomplete": "postal-code"}),
        }
        labels = {
            "profielfoto": "Profielfoto",
            "first_name": "Voornaam",
            "last_name": "Achternaam",
            "username": "Gebruikersnaam",
            "functie": "Functie",
            "telefoon": "Mobiel nummer",
            "email": "E-mailadres",
            "adres": "Straat en huisnummer",
            "postcode": "Postcode",
            "woonplaats": "Woonplaats",
            "noodcontact_naam": "Naam",
            "noodcontact_relatie": "Relatie",
            "noodcontact_telefoon": "Telefoon",
            "kleur": "Kleur",
            "in_dienst_sinds": "In dienst sinds",
            "uit_dienst_sinds": "Uit dienst sinds",
            "geboortedatum": "Geboortedatum",
        }
        # Geen uitleg bij de velden: ze spreken voor zich (ook "Relatie" — het
        # voorbeeld "partner, moeder" is op 29-09-2026 weggehaald).
        help_texts = {veld: "" for veld in fields}

    # Kopjes boven de velden, zodat het geen lange rij invulvakken wordt.
    GROEPEN = [
        # De kleur (van je rondje en je blokjes op het weekoverzicht) staat
        # bij je naam; een eigen kopje "In de app" voor één veld was te veel.
        ("", ["first_name", "last_name", "username", "functie", "rol", "geboortedatum", "kleur"]),
        ("Contact", ["telefoon", "email", "adres", "postcode", "woonplaats"]),
        ("Bij nood bellen", ["noodcontact_naam", "noodcontact_relatie", "noodcontact_telefoon"]),
        ("Rijbewijs", ["rijbewijzen"]),
        # Bepaalt wie de werkplanning op welke dag vanzelf op aanwezig zet.
        ("In dienst", ["vaste_werkdagen", "in_dienst_sinds", "uit_dienst_sinds"]),
    ]

    # Velden die de template zelf plaatst en die dus niet in de restgroep
    # moeten belanden — anders staan ze er twee keer, met dezelfde id. De
    # foto staat als penknopje in de kop (medewerkers/_gegevens.html).
    BUITEN_GROEPEN = frozenset({"profielfoto", "versie"})

    def groepen(self):
        """(kopje, velden) voor de template. Velden die dit formulier niet
        heeft — zoals het wachtwoord bij een nieuwe medewerker — komen er
        onderaan achteraan."""
        gebruikt = set(self.BUITEN_GROEPEN)
        for kop, namen in self.GROEPEN:
            velden = [self[naam] for naam in namen if naam in self.fields]
            gebruikt.update(naam for naam in namen if naam in self.fields)
            if velden:
                yield kop, velden
        rest = [veld for veld in self if veld.name not in gebruikt]
        if rest:
            yield "Wachtwoord", rest

    # Een eigen veld over het JSON-veld heen: aanvinken in plaats van een
    # lijst typen, en altijd als getallen in de volgorde van de week.
    vaste_werkdagen = forms.TypedMultipleChoiceField(
        label="Vaste werkdagen",
        required=False,
        coerce=int,
        choices=list(enumerate(WEEKDAGEN)),
        widget=WerkdagenWidget,
    )

    # Geen modelveld: de keuze zet zelf `rol`, de vaste werkdagen en uit
    # dienst (zie Medewerker.Soort en clean/save hieronder).
    rol = forms.ChoiceField(label="Rol", choices=Medewerker.Soort.choices)

    def clean_username(self):
        """Geen "SAM" naast "sam": inloggen let niet op hoofdletters
        (medewerkers/inloggen.py), dus dat zouden twee accounts met dezelfde
        naam zijn (B11). Ook het verborgen account telt mee."""
        naam = self.cleaned_data["username"]
        bezet = Medewerker.alle.filter(username__iexact=naam).exclude(pk=self.instance.pk).exists()
        if bezet:
            raise forms.ValidationError("Er bestaat al een gebruiker met deze gebruikersnaam.")
        return naam

    def clean_geboortedatum(self):
        return _geboortedatum_controleren(self)

    def clean_vaste_werkdagen(self):
        return sorted(set(self.cleaned_data["vaste_werkdagen"]))

    def clean(self):
        gegevens = super().clean()
        soort = gegevens.get("rol")
        if soort == Medewerker.Soort.INSTAPPER:
            # Een instapper werkt op oproep: hij staat alleen op de dagen die
            # je in de werkplanning zelf zet.
            gegevens["vaste_werkdagen"] = []
        elif soort == Medewerker.Soort.MEDEWERKER and not gegevens.get("vaste_werkdagen"):
            self.add_error(
                "vaste_werkdagen",
                "Vink de vaste werkdagen aan. Geen vaste dagen? Kies dan bij Rol voor Instapper.",
            )
        if soort == Medewerker.Soort.LEGEND:
            if not gegevens.get("uit_dienst_sinds"):
                gegevens["uit_dienst_sinds"] = timezone.localdate()
        elif soort:
            gegevens["uit_dienst_sinds"] = None
        return gegevens

    def save(self, commit=True):
        medewerker = super().save(commit=False)
        soort = self.cleaned_data["rol"]
        medewerker.rol = (
            Medewerker.Rol.EIGENAAR if soort == Medewerker.Soort.EIGENAAR else Medewerker.Rol.MEDEWERKER
        )
        # Net als "Uit dienst" bij Medewerkers (medewerker_dienst): een Legend
        # kan niet meer inloggen, terug naar een andere rol wel weer.
        medewerker.is_active = soort != Medewerker.Soort.LEGEND
        if commit:
            medewerker.save()
            self.save_m2m()
        return medewerker

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        if self.instance.pk:
            self.initial.setdefault("rol", self.instance.soort)
        else:
            self.initial.setdefault("rol", Medewerker.Soort.MEDEWERKER)

        beginkleur(self)


class NieuweMedewerkerForm(MedewerkerForm):
    """Hetzelfde formulier, met een eerste wachtwoord erbij.

    Dat wachtwoord is tijdelijk: je geeft het door en de medewerker zet er
    daarna zelf een ander voor in de plaats.
    """

    wachtwoord = forms.CharField(
        label="Tijdelijk wachtwoord",
        widget=forms.PasswordInput(render_value=True),
        strip=False,
        help_text=WACHTWOORD_EISEN,
        # Een Legend logt niet in en heeft er geen nodig; voor de rest
        # controleert clean() dat het er is.
        required=False,
    )

    def clean(self):
        gegevens = super().clean()
        wachtwoord = gegevens.get("wachtwoord")
        if not wachtwoord and gegevens.get("rol") != Medewerker.Soort.LEGEND:
            self.add_error("wachtwoord", "Kies een tijdelijk wachtwoord om mee in te loggen.")
        if wachtwoord:
            # Met de gegevens van de nieuwe medewerker erbij, zodat ook
            # "lijkt te veel op de gebruikersnaam" meetelt (pietjepuk99 als
            # wachtwoord voor pietjepuk99 mocht eerst, stresstest B11).
            voorlopig = Medewerker(
                username=gegevens.get("username", ""),
                first_name=gegevens.get("first_name", ""),
                last_name=gegevens.get("last_name", ""),
                email=gegevens.get("email", ""),
            )
            try:
                validate_password(wachtwoord, user=voorlopig)
            except forms.ValidationError as fout:
                self.add_error("wachtwoord", fout)
        return gegevens

    def save(self, commit=True):
        medewerker = super().save(commit=False)
        if self.cleaned_data.get("wachtwoord"):
            medewerker.set_password(self.cleaned_data["wachtwoord"])
        else:
            medewerker.set_unusable_password()
        if commit:
            medewerker.save()
        return medewerker


class EigenGegevensForm(VersieMixin, RijbewijzenMixin, ProfielfotoMixin, forms.ModelForm):
    """Wat je van jezelf mag wijzigen op /mijn-profiel/.

    Niet je rol, gebruikersnaam, functie of datum in dienst: dat zijn
    gegevens van de werkgever over jou, niet van jou over jezelf. Wat je hier
    wél verandert is waar jij als enige de juiste waarde van kent — je
    nummer, je adres, wie ze bellen als er iets gebeurt.
    """

    class Meta:
        model = Medewerker
        fields = [
            "profielfoto",
            "first_name", "last_name", "geboortedatum",
            "telefoon", "email", "adres", "postcode", "woonplaats",
            "noodcontact_naam", "noodcontact_relatie", "noodcontact_telefoon",
            "rijbewijzen", "kleur",
        ]
        widgets = MedewerkerForm.Meta.widgets
        labels = MedewerkerForm.Meta.labels
        help_texts = {veld: "" for veld in fields}

    # De foto plaatst de template zelf, als penknopje in de kop.
    BUITEN_GROEPEN = frozenset({"profielfoto", "versie"})

    GROEPEN = [
        ("", ["first_name", "last_name", "geboortedatum", "kleur"]),
        ("Contact", ["telefoon", "email", "adres", "postcode", "woonplaats"]),
        ("Bij nood bellen", ["noodcontact_naam", "noodcontact_relatie", "noodcontact_telefoon"]),
        ("Rijbewijs", ["rijbewijzen"]),
    ]

    groepen = MedewerkerForm.groepen

    def clean_geboortedatum(self):
        return _geboortedatum_controleren(self)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["first_name"].required = True
        beginkleur(self)


class BackupMailForm(forms.ModelForm):
    """Waar de wekelijkse back-up heen gaat. Alleen voor een eigenaar; de
    view laat een medewerker hier niet bij (uren/backup.py)."""

    class Meta:
        model = Medewerker
        fields = ["backup_email"]
        labels = {"backup_email": "Back-up sturen naar"}
        widgets = {
            "backup_email": forms.EmailInput(
                attrs={"inputmode": "email", "autocomplete": "email", "placeholder": "naam@voorbeeld.nl"}
            ),
        }


class EigenWachtwoordForm(forms.Form):
    """Je eigen wachtwoord wijzigen. Het oude erbij, want wie even bij een
    ingelogd toestel staat mag het niet zomaar kunnen overnemen."""

    huidig = forms.CharField(label="Huidig wachtwoord", widget=forms.PasswordInput, strip=False)
    nieuw = forms.CharField(
        label="Nieuw wachtwoord",
        widget=forms.PasswordInput,
        strip=False,
        help_text=WACHTWOORD_EISEN,
    )

    def __init__(self, gebruiker, *args, **kwargs):
        self.gebruiker = gebruiker
        super().__init__(*args, **kwargs)

    def clean_huidig(self):
        huidig = self.cleaned_data["huidig"]
        if not self.gebruiker.check_password(huidig):
            raise forms.ValidationError("Dat is niet je huidige wachtwoord.")
        return huidig

    def clean_nieuw(self):
        nieuw = self.cleaned_data["nieuw"]
        validate_password(nieuw, self.gebruiker)
        return nieuw

    def opslaan(self):
        self.gebruiker.set_password(self.cleaned_data["nieuw"])
        self.gebruiker.save()


class InlogForm(AuthenticationForm):
    """Django's inlogformulier met een rem op raden (medewerkers/rem.py, B5)."""

    def clean(self):
        naam = (self.cleaned_data.get("username") or "").strip()
        if naam and self.request is not None and rem.inloggen_geblokkeerd(self.request, naam):
            raise forms.ValidationError(rem.TE_VEEL_POGINGEN, code="te_veel")
        try:
            gegevens = super().clean()
        except forms.ValidationError:
            if naam and self.request is not None:
                rem.inloggen_mislukt(self.request, naam)
            raise
        if naam:
            rem.inloggen_gelukt(naam)
        return gegevens


class WachtwoordVergetenForm(PasswordResetForm):
    """"Wachtwoord vergeten" op de inlogpagina: je e-mailadres, en er gaat een
    link naar het adres op je profiel. Wat er gebeurt en wat niet (geen mail
    naar wie uit dienst is, dezelfde melding bij een onbekend adres) doet
    Django's eigen formulier; hier alleen het Nederlandse label."""

    email = forms.EmailField(
        label="E-mailadres",
        max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "email", "inputmode": "email", "autofocus": True}),
    )

    def save(self, *args, request=None, **kwargs):
        # Hooguit een paar mails per adres per uur (rem.py, B5). Daarboven
        # gewoon hetzelfde scherm, zonder mail.
        if not rem.reset_toegestaan(request, self.cleaned_data["email"]):
            return
        return super().save(*args, request=request, **kwargs)


class NieuwWachtwoordForm(SetPasswordForm):
    """Het nieuwe wachtwoord kiezen via de link uit de mail, met dezelfde
    eisen erbij als op Mijn profiel."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].label = "Nieuw wachtwoord"
        self.fields["new_password1"].help_text = WACHTWOORD_EISEN
        self.fields["new_password2"].label = "Nog een keer"
        self.fields["new_password2"].help_text = ""
