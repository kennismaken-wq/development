from django import forms
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

from medewerkers.models import Medewerker
from medewerkers.versie import VersieMixin

from .models import Klus


class KlusSelect(forms.Select):
    """Keuzelijst van klussen met soort en staat per optie erbij, zodat
    static/js/kluskiezer.js er een zoekbare lijst met pillen van kan maken —
    Alle/Aanleg/Onderhoud/Van Ee, Alle/Actief/Afgerond, of allebei. Welke rijen een
    scherm toont staat in `data-pillen` op de wrapper in de template; deze
    widget levert alleen de gegevens waar dat script op filtert.

    De <select> zelf blijft gewoon de waarde die gepost wordt, en zonder
    javascript gewoon zichtbaar en bruikbaar.

    "altijd" op de lege keuze ("Kies een klus", "Algemeen"): die moet onder
    elke pil zichtbaar blijven."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        optie = super().create_option(name, value, label, selected, index, subindex, attrs)
        # value is een ModelChoiceIteratorValue met de klus erachter; alleen
        # bij de lege keuze is het een kale lege string.
        klus = getattr(value, "instance", None)
        optie["attrs"]["data-soort"] = klus.soort if klus is not None else "altijd"
        if klus is None:
            optie["attrs"]["data-staat"] = "altijd"
        else:
            optie["attrs"]["data-staat"] = "actief" if klus.actief else "inactief"
            # Waar de klus is, om op te zoeken en om te tonen. Een medewerker
            # weet vaak niet hoe een klus heet, wel dat hij in Leiden was; en
            # een vaste opdrachtgever heeft klussen op tien adressen (gesprek
            # Maarten, 01-10-2026).
            waar = ", ".join(deel for deel in (klus.adres, klus.plaats) if deel)
            if waar:
                optie["attrs"]["data-waar"] = waar
            optie["attrs"]["data-zoek"] = " ".join(
                deel for deel in (klus.naam, klus.opdrachtgever, waar) if deel
            )
            # "Ingepland" / "Laatst gebruikt" bij uren schrijven (uren.forms.UurblokForm._op_volgorde)
            hint = getattr(self, "hints", {}).get(klus.pk)
            if hint:
                optie["attrs"]["data-hint"] = hint
        return optie


class KlusForm(VersieMixin, forms.ModelForm):
    """Klus aanmaken en bijwerken. Alleen de eigenaar komt hier.

    Bewust weinig velden: SPEC §3 zet het uitgebreide klantbestand
    (contracttype, factuurperiode) in fase 2. Meer dan dit hoeft nu niet.

    De veldvolgorde is de beslisboom van het scherm en geen alfabet:

        1. soort          — ritme: eenmalig of doorlopend
        2. opdrachtgever  — wie (verplicht, met suggesties uit wat er al staat)
        3. adres/plaats   — waar (voorgevuld uit de klussen die deze
                            opdrachtgever al heeft, zie klussen.opdrachtgevers)
        4. naam           — volgt uit 2 en 3, dus komt erna
        5. startdatum     — alleen bij eenmalig

    Stap 3 en 4 worden voorgesteld door static/js/klusformulier.js; zonder
    javascript blijft het een gewoon formulier waarin je alles zelf typt en
    valideert de server hetzelfde.
    """

    # Twee keuzepillen in plaats van een vinkje "Actief": wat een vinkje uit
    # betekent moest je weten, "Afgerond" leest iedereen (gesprek Maarten,
    # 01-10-2026). Zelfde woord als de pil op het klussenoverzicht. "True"/
    # "False" als waarden zodat een bestaande klus vanzelf op de goede pil
    # staat: Django vergelijkt de beginwaarde als tekst.
    actief = forms.TypedChoiceField(
        label="Staat",
        choices=[("True", "Actief"), ("False", "Afgerond")],
        coerce=lambda waarde: waarde == "True",
        widget=forms.RadioSelect,
        initial="True",
    )
    # Zet de klus vanaf de startdatum dit aantal werkdagen op de werkplanning
    # (feedback Maarten, 29-10-2026; sinds 02-11 ook bij bestaande klussen).
    # Geen modelveld: wat er gepland staat zijn de Klusdagen zelf, en daar pas
    # je het daarna ook aan. Zie klussen.views.plan_werkdagen.
    aantal_werkdagen = forms.IntegerField(
        label="Aantal werkdagen",
        required=False,
        min_value=1,
        max_value=120,
        widget=forms.NumberInput(attrs={"inputmode": "numeric", "placeholder": "bv. 5"}),
    )

    class Meta:
        model = Klus
        fields = [
            "soort", "opdrachtgever", "email", "adres", "plaats", "naam", "startdatum",
            "afrekening", "factuurperiode", "begrote_uren",
            "beschrijving", "betrokkenen", "kleur", "actief", "gefactureerd",
        ]
        widgets = {
            # Twee keuzepillen in plaats van een <select>: dit is de keuze die
            # bepaalt wat de rest van het formulier betekent, en die hoort er
            # niet uit te zien als het minst belangrijke veld op het scherm.
            # De opmaak zit in .keuzepil (app.css), hetzelfde component als de
            # standen op het aanwezigheidsscherm.
            "soort": forms.RadioSelect,
            # Zelfde keuzepillen. Niets gekozen = wat bij de soort hoort, zie
            # Klus.STANDAARD_AFSPRAAK.
            "afrekening": forms.RadioSelect,
            "factuurperiode": forms.RadioSelect,
            "begrote_uren": forms.NumberInput(attrs={"inputmode": "numeric", "placeholder": "bv. 120"}),
            # format="%Y-%m-%d" is verplicht bij type="date": zonder dat rendert
            # Django een bestaande datum in het Nederlandse formaat en toont de
            # browser een leeg veld.
            "startdatum": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            # autocapitalize="words": een telefoontoetsenbord zet standaard
            # alleen de eerste letter van het veld groot ("Dijkweg 12" wordt
            # dan "Dijkweg 12", maar "fam. vermeer" blijft "Fam. vermeer").
            # Dit zijn allemaal namen en adressen, dus elk woord een hoofdletter.
            "naam": forms.TextInput(attrs={"autocapitalize": "words"}),
            "opdrachtgever": forms.TextInput(attrs={"autocapitalize": "words"}),
            # Zelfde reden als bij het adres: niet het eigen mailadres van de
            # medewerker voorstellen. inputmode geeft het @-toetsenbord.
            "email": forms.EmailInput(attrs={"autocomplete": "off", "inputmode": "email", "autocapitalize": "none"}),
            # autocomplete uit: de browser zou hier het thuisadres van de
            # medewerker voorstellen, terwijl dit het adres van de klant is.
            "adres": forms.TextInput(attrs={"autocapitalize": "words", "autocomplete": "off"}),
            "plaats": forms.TextInput(attrs={"autocapitalize": "words", "autocomplete": "off"}),
            "beschrijving": forms.Textarea(attrs={"rows": 4}),
            "kleur": forms.TextInput(attrs={"type": "color"}),
            "betrokkenen": forms.CheckboxSelectMultiple,
        }
        labels = {
            "betrokkenen": "Betrokken",
            "gefactureerd": "Gefactureerd",
            "afrekening": "Afrekening",
            "factuurperiode": "Factureren",
            "begrote_uren": "Begrote uren (bij onderhoud: per jaar)",
            "naam": "Naam",
            "soort": "Soort",
            "startdatum": "Startdatum",
            "opdrachtgever": "Opdrachtgever",
            "email": "E-mail opdrachtgever",
            "adres": "Adres",
            "plaats": "Plaats",
            "beschrijving": "Beschrijving",
            "kleur": "Kleur in het planbord",
        }
        help_texts = {veld: "" for veld in fields}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Verplicht in dít formulier, terwijl het modelveld blank=True blijft:
        # bestaande klussen zonder opdrachtgever moeten nog te bewerken zijn en
        # /beheer/ mag 'm leeg laten. Zonder opdrachtgever valt een klus buiten
        # elke suggestie en elke waarschuwing hieronder — dan is "Onderhoud
        # vaste klanten" weer de bak waarin alles verdwijnt.
        # Niet via required=True maar in clean(): bij Van Ee staat het veld niet
        # in beeld en vult de server de opdrachtgever zelf in.
        self.fields["opdrachtgever"].required = False
        # Geen lege pil "---------": niets aantikken is hier al een keuze.
        for veld in ("afrekening", "factuurperiode"):
            self.fields[veld].choices = [k for k in self.fields[veld].choices if k[0]]
        # Iedereen die nu in dienst is, de eigenaar ook. Wie al betrokken was
        # en inmiddels uit dienst is, blijft kiesbaar: anders verdwijnt hij
        # stilletjes uit de klus zodra iemand het formulier opslaat.
        al_betrokken = self.instance.betrokkenen.values("pk") if self.instance.pk else []
        self.fields["betrokkenen"].queryset = Medewerker.objects.filter(
            Q(is_active=True, uit_dienst_sinds__isnull=True) | Q(pk__in=al_betrokken)
        ).order_by(Lower("first_name"), Lower("last_name"))
        if not self.instance.pk:
            # Nieuwe klus: de kleur wordt automatisch toegewezen (zie
            # klussen.views.klus_nieuw / klussen.kleuren.volgende_kleur), dus
            # hier geen kleurkiezer tonen.
            self.fields["kleur"].widget = forms.HiddenInput()
            self.fields["kleur"].required = False
        if self.instance.pk and not self.initial.get("kleur"):
            # Een kleurkiezer kan niet leeg zijn; zonder beginwaarde toont de
            # browser zwart en lijkt er een kleur gekozen die er niet is.
            self.initial["kleur"] = "#95BF1D"

    def clean(self):
        gegevens = super().clean()
        if gegevens.get("soort") == Klus.Soort.VAN_EE:
            # Bij Van Ee is de opdrachtgever altijd dezelfde; wat telt is waar
            # het werk is. Het formulier vraagt daarom alleen het uitvoeradres
            # (verzoek Thijmen, 01-10-2026) en de opdrachtgever staat vast.
            gegevens["opdrachtgever"] = Klus.Soort.VAN_EE.label
            if not (gegevens.get("adres") or "").strip():
                self.add_error("adres", "Vul het uitvoeradres in.")
        elif not (gegevens.get("opdrachtgever") or "").strip():
            self.add_error("opdrachtgever", "Vul de opdrachtgever in.")
        # Een onderhoudsklant is een terugkerende afspraak zonder einddatum en
        # zonder begin (SPEC §1); een startdatum zou daar niets betekenen.
        if gegevens.get("soort") == Klus.Soort.ONDERHOUD:
            gegevens["startdatum"] = None
            gegevens["aantal_werkdagen"] = None
        elif not gegevens.get("startdatum"):
            self.add_error("startdatum", "Vul de startdatum van de klus in.")
        # Een nieuwe klus waar niets is aangetikt krijgt wat bij de soort
        # hoort. Bij een bestaande klus staat de pil al op wat er was.
        standaard = Klus.STANDAARD_AFSPRAAK.get(gegevens.get("soort"))
        if standaard:
            gegevens["afrekening"] = gegevens.get("afrekening") or standaard[0]
            gegevens["factuurperiode"] = gegevens.get("factuurperiode") or standaard[1]
        return gegevens


class MeerdereBestandenInvoer(forms.ClearableFileInput):
    """Django's standaardveld neemt één bestand aan. Vanaf een telefoon
    selecteer je zelden één foto, dus hier mogen het er meer zijn."""

    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        if hasattr(files, "getlist"):
            return files.getlist(name)
        enkel = files.get(name)
        return [enkel] if enkel else []


class MeerdereBestandenVeld(forms.FileField):
    # Wat de telefoon mag aanbieden als je het veld opent. Zonder accept zet
    # iOS er ook "video opnemen" bij, en een filmpje van een paar honderd MB
    # belandt dan als "document" in het klusdossier — niet te tonen, en precies
    # het opslagprobleem uit SPEC §6. Met deze lijst blijft het foto's maken,
    # foto's uit de rol, en de documenten die in een dossier horen.
    TOEGESTAAN = "image/*,.pdf,.doc,.docx,.xls,.xlsx,.txt"

    def __init__(self, *args, **kwargs):
        kwargs.setdefault(
            "widget",
            MeerdereBestandenInvoer(attrs={"multiple": True, "accept": self.TOEGESTAAN}),
        )
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        controleer = super().clean
        if not isinstance(data, (list, tuple)):
            data = [data] if data else []
        if not data and self.required:
            raise forms.ValidationError(self.error_messages["required"], code="required")
        return [controleer(los, initial) for los in data]


class BijlageForm(forms.Form):
    """Het uploadveld. Werkt op drie plekken: bij een klus, bij een uurblok en
    in de fotodropbox — het verschil zit in de view, niet hier."""

    bestanden = MeerdereBestandenVeld(label="Bestanden")
    # Standaard vandaag, maar aanpasbaar: een foto wordt vaak pas 's avonds
    # of een dag later geupload, en moet dan bij de werkdag blijven horen
    # waar hij op slaat, niet bij de uploaddag. Niet verplicht: de widget
    # vult 'm altijd vooraf in zodra iemand het scherm opent, maar wie dit
    # veld zonder waarde post (geen browser, of een oud script) krijgt in de
    # view alsnog vandaag als datum in plaats van een foutmelding.
    datum = forms.DateField(
        label="Datum",
        required=False,
        initial=timezone.localdate,
        # format="%Y-%m-%d" is verplicht: zonder expliciet formaat rendert
        # Django de beginwaarde in het Nederlandse datumformaat (bv.
        # "13-09-2026"), en een HTML5 <input type="date"> accepteert alleen
        # ISO (YYYY-MM-DD) — bij een mismatch verwerpt de browser de waarde
        # stilletjes en toont hij een leeg veld in plaats van vandaag.
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    # De toelichting geldt voor alles wat je in één keer selecteert. Wie per
    # foto iets kwijt wil, uploadt ze los.
    toelichting = forms.CharField(
        label="Toelichting",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    # Alleen bij een document in beeld (zie klussen/_uploadveld.html en
    # klussen.views.bijlage_toevoegen). Niemand aangevinkt is iedereen; zie
    # Bijlage.zichtbaar_voor.
    zichtbaar_voor = forms.ModelMultipleChoiceField(
        label="Alleen zichtbaar voor",
        queryset=Medewerker.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["zichtbaar_voor"].queryset = kiesbare_medewerkers()


def kiesbare_medewerkers():
    """Wie je in "Alleen zichtbaar voor" kunt aanvinken. De eigenaar ziet
    altijd alles, en wie uit dienst is hoeft niets te zien: die staan er dus
    niet tussen."""
    return Medewerker.objects.filter(
        rol=Medewerker.Rol.MEDEWERKER, uit_dienst_sinds__isnull=True
    ).order_by(Lower("first_name"), Lower("last_name"))


class ZichtbaarheidForm(forms.Form):
    """Achteraf wijzigen wie een document ziet (feedback Maarten, 29-10-2026):
    bij het uploaden vergeten af te schermen, of de voorman is gewisseld.
    Zelfde veld als bij uploaden; zie klussen.views.bijlage_zichtbaarheid."""

    zichtbaar_voor = forms.ModelMultipleChoiceField(
        label="Alleen zichtbaar voor",
        queryset=Medewerker.objects.none(),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["zichtbaar_voor"].queryset = kiesbare_medewerkers()


class AlleenFotosForm(BijlageForm):
    """Zelfde uploadveld als BijlageForm, maar voor de fotodropbox: een
    document zonder klus eronder heeft sinds de foto tab geen documentenlijst
    meer toont nergens een plek om terug te vinden (zie klussen/views.py:fotos
    en bijlage_toevoegen). Het bestandenveld biedt daarom alleen foto's aan;
    de server wijst een document hier alsnog af, mocht iemand het via de
    bestandenkiezer toch selecteren.

    Optioneel keuzeveld "klus": blijft leeg, dan landt de foto in de
    fotodropbox zoals altijd. Kies je er een bij, dan gaat de bijlage
    meteen naar dat klusdossier — zelfde route als _doel_van() in
    klussen/views.py al kent voor het klusdossier zelf, alleen nu ook
    zichtbaar vanuit de dropbox."""

    klus = forms.ModelChoiceField(
        label="Klus",
        queryset=Klus.objects.all(),  # Meta.ordering = ["-actief", "naam"]
        required=False,
        empty_label="Algemeen",
        # Zoekbare kiezer i.p.v. de systeemlijst van de telefoon — zie
        # klussen/_uploadveld.html. Dit is de enige klussenlijst in de app waar
        # ook de afgeronde klussen in staan, dus hier twee rijen pillen: soort
        # én staat.
        widget=KlusSelect(attrs={"class": "klus-kiezer-select"}),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bestanden"].widget.attrs["accept"] = "image/*"
        # Zelfde bestandsknopje als UurblokFotosForm hieronder: "Foto's
        # kiezen" met het galerij-icoon in plaats van de generieke
        # documentknop, want hier kan toch nooit iets anders dan een foto in.
        self.fields["bestanden"].widget.attrs.update(
            {"data-knoptekst": "Foto's kiezen", "data-knopicoon": "foto"}
        )
        # Zelfde "(afgerond)"-label als de klus-filter op /fotos/, zodat een
        # afgeronde klus in deze lijst herkenbaar blijft van een lopende.
        self.fields["klus"].label_from_instance = (
            lambda klus: f"{klus.naam} (afgerond)" if not klus.actief else klus.naam
        )


class KlusFotoForm(BijlageForm):
    """Zelfde uploadveld als BijlageForm, maar biedt alleen foto's aan: voor
    het foto-'+'-knopje op een klusdossier/uurblok (_fotoraster.html). Dat
    scherm heeft al een eigen "Documenten"-tabblad met eigen dialoog
    (_documentdialoog.html) voor alles wat geen foto is, dus deze knop hoeft
    nooit iets anders te accepteren.

    Dat is niet alleen netter maar ook nodig: BijlageForm zet accept op
    "image/*" plus een stapel documentextensies (zie MeerdereBestandenVeld),
    en die combinatie laat de fotokiezer op sommige Android-toestellen
    helemaal geen foto's/galerij meer zien — alleen nog de generieke
    bestandsbrowser. Met accept="image/*" alleen komt de galerij wel terug."""

    def __init__(self, *args, **kwargs):
        # Eigen id's: dit formulier staat op het klusdossier en het uurblok
        # samen met de BijlageForm van de documentdialoog. Met dezelfde
        # id_bestanden opende het label "Foto's kiezen" het bestandsveld van
        # de documentdialoog; de foto's kwamen daar terecht en hier bleef
        # "Nog niets gekozen" staan (melding Maarten, 29-10-2026).
        kwargs.setdefault("auto_id", "id_foto_%s")
        super().__init__(*args, **kwargs)
        self.fields["bestanden"].widget.attrs["accept"] = "image/*"
        self.fields["bestanden"].widget.attrs.update(
            {"data-knoptekst": "Foto's kiezen", "data-knopicoon": "foto"}
        )


class NieuweKlusBijlagenForm(BijlageForm):
    """De twee uploadvelden naast het aanmaakformulier van een klus.

    Twee en niet één, want bij het aanmaken heb je sowieso twee stapels: foto's
    van hoe het er nu bij ligt, en de tekening of offerte die je van de klant
    kreeg. Met één veld plus een vinkje moet Maarten nadenken over de
    categorie; met twee velden wordt die vraag niet gesteld — en dat past bij
    "geen hinttekst" uit SPEC §5.

    Het verschil zit niet in het bestandstype maar in waar het terechtkomt:
    `documenten` slaat op met forceer_document (zie klussen.views), dus ook een
    gefotografeerde tekening blijft een document en verschijnt niet tussen de
    werkfoto's in het fotoraster. Precies waarom die vlag bestaat.

    Kiezen is bij beide geen verplichte stap: een klus zonder bijlagen moet
    gewoon aan te maken zijn."""

    documenten = MeerdereBestandenVeld(label="Technische documenten", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["bestanden"].required = False
        self.fields["bestanden"].label = "Foto's"
        # Alleen foto's aanbieden in dit veld. Een document dat hier toch
        # gekozen wordt gaat niet verloren: de view zet het bij de documenten
        # en zegt dat ook (zie klussen.views.klus_nieuw). Weigeren zou hier
        # betekenen dat de klus al bestaat maar de offerte weg is.
        self.fields["bestanden"].widget.attrs["accept"] = "image/*"
        self.fields["bestanden"].widget.attrs.update(
            {"data-knoptekst": "Foto's kiezen", "data-knopicoon": "foto"}
        )
        self.fields["documenten"].widget.attrs["data-knoptekst"] = "Documenten kiezen"
