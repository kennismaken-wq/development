import uuid
from datetime import date, timedelta
from urllib.parse import urlencode
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import Prefetch, Q
from django.http import FileResponse, Http404, HttpResponse, HttpResponseNotAllowed
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.text import slugify
from django.views.decorators.clickjacking import xframe_options_sameorigin
from django.views.decorators.http import require_POST

from medewerkers.rechten import alleen_eigenaar
from uren import export as uren_export
from uren import bezetting, totalen
from uren.models import Klusdag

from . import afbeeldingen, bestandstypen, gesprek, kleuren, opdrachtgevers, pdf_thumbnails, volgorde, voorbeeld
from .forms import AlleenFotosForm, BijlageForm, KlusForm, KlusFotoForm, NieuweKlusBijlagenForm, ZichtbaarheidForm
from .fotoposts import groepeer_in_posts
from .models import Bijlage, Klus, Notitie


# Hoe lang een identieke notitie of klus als dubbele tik telt en niet als
# nieuwe (zie notitie_toevoegen en klus_nieuw).
DUBBEL_BINNEN = timedelta(seconds=30)


# Voor klusformulier.js: welke afrekening en factuurperiode bij een soort
# horen, zodat de pillen meespringen als je de soort kiest.
STANDAARD_AFSPRAAK_JSON = {str(soort): [str(a), str(p)] for soort, (a, p) in Klus.STANDAARD_AFSPRAAK.items()}


def _terug_naar(request, standaard):
    """Na uploaden terug naar het scherm waar je vandaan kwam.

    Het adres komt uit een formulierveld, dus het moet gecontroleerd worden:
    zonder deze check kan een link van buitenaf iemand na het uploaden naar een
    andere site sturen.
    """
    gevraagd = request.POST.get("terug") or request.GET.get("terug")
    if gevraagd and url_has_allowed_host_and_scheme(
        gevraagd, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return redirect(gevraagd)
    return redirect(standaard)


def _terugpijl(request):
    """Waar het terugpijltje heen moet: het scherm waar je vandaan kwam.

    Wie een klus opent of aanmaakt vanaf bijvoorbeeld het startscherm of de
    werkplanning, krijgt dat adres mee als ?terug=. Alleen een pad op deze
    site: zonder die controle stuurt een link van buitenaf je via het pijltje
    naar een andere site. Leeg als er niets (bruikbaars) is meegegeven.
    """
    terug = request.GET.get("terug", "")
    if terug.startswith("/") and url_has_allowed_host_and_scheme(
        terug, allowed_hosts={request.get_host()}, require_https=request.is_secure()
    ):
        return terug
    return ""


def _met_terug(adres, terugpijl):
    """`adres` met de weg terug erachter, zodat die een scherm verder meegaat."""
    return f"{adres}?{urlencode({'terug': terugpijl})}" if terugpijl else adres


def _doel_van(request):
    """Waar de bijlage aan hangt: een klus, een uurblok, of geen van beide.

    Dat laatste is de fotodropbox — losse foto's die (nog) bij geen klus horen.
    """
    from uren.models import Uurblok

    klus = uurblok = None
    if klus_pk := request.POST.get("klus") or request.GET.get("klus"):
        klus = get_object_or_404(Klus, pk=klus_pk)
    if blok_pk := request.POST.get("uurblok") or request.GET.get("uurblok"):
        uurblok = get_object_or_404(Uurblok, pk=blok_pk)
        # Alleen bij je eigen uren; de eigenaar mag elk blok bekijken en dus
        # ook iets aanvullen. Een blok van een collega bestaat voor een
        # medewerker niet (zie uren.views._uurblok_detail_context).
        if uurblok.medewerker_id != request.user.pk and not request.user.is_eigenaar:
            raise Http404
        # Hangt de bijlage aan een uurblok, dan hoort hij ook in het dossier
        # van de klus waarop dat blok geschreven is.
        klus = klus or uurblok.klus
    return klus, uurblok


def bewaar_bijlage(bestand, datum, toelichting, klus, uurblok, gebruiker, batch=None, forceer_document=False):
    """Eén geüpload bestand wegschrijven. Foto's verkleind, documenten zoals ze zijn.

    `batch` is het gedeelde kenmerk van een upload met meerdere bestanden
    tegelijk (zie batch_van_upload hieronder) — daarmee kan het fotoraster ze
    als één post tonen. Leeg bij een upload van één bestand.

    `forceer_document` slaat het bestand altijd op als document, ook als het
    er als foto uitziet — voor de documentenlijst van een klusdossier/uurblok,
    waar bijvoorbeeld een foto van een tekening thuishoort en niet tussen de
    werkfoto's in het fotoraster moet verschijnen (zie
    klussen.views.bijlage_toevoegen). Zo'n bestand blijft dan ook ongemoeid
    zoals elk ander document, in plaats van verkleind te worden.

    Publiek (geen underscore): ook het uren-toevoegformulier hangt hier een
    foto mee op (zie uren.views.uurblok_nieuw), niet alleen deze module.
    """
    naam = bestand.name
    # Hier en niet in het formulier: alle drie de uploadroutes komen hierlangs,
    # en ze vangen BestandNietLeesbaar al per bestand op (zie bestandstypen).
    if not bestandstypen.toegestaan(naam):
        raise afbeeldingen.BestandNietLeesbaar(bestandstypen.WEIGERTEKST)
    hoofd, thumbnail = (None, None) if forceer_document else afbeeldingen.versies_van(bestand, naam)

    bijlage = Bijlage(
        soort=Bijlage.Soort.FOTO if hoofd else Bijlage.Soort.DOCUMENT,
        datum=datum,
        toelichting=toelichting,
        originele_naam=Path(naam).name[:255],
        klus=klus,
        uurblok=uurblok,
        toegevoegd_door=gebruiker,
        batch=batch,
    )
    if hoofd:
        basis = Path(naam).stem
        bijlage.bestand.save(f"{basis}.jpg", hoofd, save=False)
        bijlage.thumbnail.save(f"{basis}.jpg", thumbnail, save=False)
    else:
        document_thumbnail = pdf_thumbnails.thumbnail_van(bestand, naam) or afbeeldingen.thumbnail_van(bestand, naam)
        bestand.seek(0)
        bijlage.bestand.save(naam, ContentFile(bestand.read()), save=False)
        if document_thumbnail:
            bijlage.thumbnail.save(f"{Path(naam).stem}.jpg", document_thumbnail, save=False)
    bijlage.save()
    return bijlage


def zonder_lege_bestanden(request, *velden):
    """request.FILES zonder bestanden van 0 bytes, met per leeg bestand een
    melding. Eerst maakte één leeg bestand (een mislukte download, een kapotte
    foto uit WhatsApp) de hele upload ongeldig, met de melding "Kies eerst een
    bestand." terwijl je er wél een koos (U11, Floris 03-10-2026)."""
    bestanden = request.FILES.copy()
    for veld in velden:
        gekozen = request.FILES.getlist(veld)
        for leeg in (bestand for bestand in gekozen if not bestand.size):
            messages.error(request, f"{leeg.name} is leeg (0 bytes) en is niet toegevoegd.")
        bestanden.setlist(veld, [bestand for bestand in gekozen if bestand.size])
    return bestanden


def batch_van_upload(bestanden):
    """Eén gedeeld kenmerk voor alle bestanden uit dezelfde upload, zodat het
    fotoraster ze als post bij elkaar kan tonen. Bij één bestand is er niets
    te groeperen, dus dan blijft het leeg."""
    return uuid.uuid4() if len(bestanden) > 1 else None


@login_required
def bijlage_toevoegen(request):
    klus, uurblok = _doel_van(request)
    standaard = klus.get_absolute_url() if klus else reverse("fotos")
    if request.method != "POST":
        return redirect(standaard)

    bestanden = zonder_lege_bestanden(request, "bestanden")
    formulier = BijlageForm(request.POST, bestanden)
    if not formulier.is_valid():
        if formulier.errors.get("datum"):
            messages.error(request, "Vul een geldige datum in.")
        elif not request.FILES.getlist("bestanden"):
            messages.error(request, "Kies eerst een bestand.")
        return _terug_naar(request, standaard)

    datum = formulier.cleaned_data["datum"] or timezone.localdate()
    toelichting = formulier.cleaned_data["toelichting"]
    # Geen klus en geen uurblok: dit is de fotodropbox (de "+" op de foto tab).
    # Daar mag geen document meer bij, want die heeft sinds het verdwijnen van
    # de documentenlijst op dat scherm nergens een plek om terug te vinden.
    alleen_fotos = klus is None and uurblok is None
    # Gezet door _documentdialoog.html: die upload hoort in de documentenlijst,
    # ook als het bestand een foto is. Kan dus nooit samen met alleen_fotos
    # gelden — de fotodropbox toont die dialoog niet.
    forceer_document = not alleen_fotos and request.POST.get("forceer_document") == "1"
    batch = batch_van_upload(formulier.cleaned_data["bestanden"])
    # Afschermen bij het uploaden kan alleen de eigenaar, en alleen een
    # document: het veld staat ook alleen dan in beeld
    # (klussen/_uploadveld.html). Een foto is voor het hele team. Een
    # medewerker kan zijn eigen document achteraf afschermen, via het slotje
    # op de tegel (bijlage_zichtbaarheid).
    afgeschermd_voor = (
        formulier.cleaned_data["zichtbaar_voor"] if request.user.is_eigenaar and forceer_document else []
    )
    gelukt = 0
    for bestand in formulier.cleaned_data["bestanden"]:
        if alleen_fotos and not afbeeldingen.lijkt_afbeelding(bestand.name):
            messages.error(request, f"{bestand.name}: hier kan alleen een foto bij, geen document.")
            continue
        try:
            bijlage = bewaar_bijlage(bestand, datum, toelichting, klus, uurblok, request.user, batch, forceer_document)
        except afbeeldingen.BestandNietLeesbaar as probleem:
            # De rest van de selectie wel doorzetten: wie acht foto's uploadt
            # wil niet alles opnieuw doen omdat er één niet deugt.
            messages.error(request, f"{bestand.name}: {probleem}")
        else:
            if afgeschermd_voor:
                bijlage.zichtbaar_voor.set(afgeschermd_voor)
            gelukt += 1

    if gelukt:
        messages.success(request, f"{gelukt} bestand{'en' if gelukt > 1 else ''} toegevoegd.")
    return _terug_naar(request, standaard)


@login_required
def bijlage_verwijderen(request, pk):
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    bijlage = get_object_or_404(Bijlage, pk=pk)
    if not bijlage.mag_verwijderen(request.user):
        raise Http404
    standaard = bijlage.klus.get_absolute_url() if bijlage.klus else reverse("fotos")
    bijlage.delete()
    messages.success(request, "Verwijderd.")
    return _terug_naar(request, standaard)


@login_required
def bijlage_zichtbaarheid(request, pk):
    """Achteraf wijzigen wie een document ziet (feedback Maarten, 29-10-2026).
    Mag wie het document toevoegde en de eigenaar — dezelfde regel als
    verwijderen. Een foto is voor het hele team en valt hier dus buiten."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    bijlage = get_object_or_404(Bijlage, pk=pk)
    if bijlage.is_foto or not bijlage.mag_verwijderen(request.user):
        raise Http404
    standaard = bijlage.klus.get_absolute_url() if bijlage.klus else reverse("fotos")
    formulier = ZichtbaarheidForm(request.POST, prefix="zicht")
    if formulier.is_valid():
        lijst = formulier.cleaned_data["zichtbaar_voor"]
        bijlage.zichtbaar_voor.set(lijst)
        if lijst:
            namen = ", ".join(m.naam for m in lijst)
            messages.success(request, f"{bijlage.toonnaam} is nu alleen zichtbaar voor {namen}.")
        else:
            messages.success(request, f"{bijlage.toonnaam} is nu voor iedereen zichtbaar.")
    return _terug_naar(request, standaard)


@login_required
def post_verwijderen(request, batch):
    """Het kruisje op een collagekaart in het fotoraster: verwijdert in één
    keer alle foto's van die post (zelfde batch). Ze komen uit dezelfde
    upload en hebben dus dezelfde toegevoegd_door, dus rechten checken op de
    eerste foto geldt voor de hele post."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    bijlagen = list(Bijlage.objects.filter(batch=batch))
    if not bijlagen or not bijlagen[0].mag_verwijderen(request.user):
        raise Http404
    standaard = bijlagen[0].klus.get_absolute_url() if bijlagen[0].klus else reverse("fotos")
    for bijlage in bijlagen:
        bijlage.delete()
    messages.success(request, "Verwijderd.")
    return _terug_naar(request, standaard)


# Sameorigin in plaats van de algemene DENY: een pdf wordt op een computer in
# de overlay van onze eigen pagina getoond (klussen/_fotopopup.html). Andere
# sites mogen deze bestanden nog steeds niet insluiten.
@xframe_options_sameorigin
@login_required
def media_bestand(request, pad):
    """Geüploade bestanden uitleveren, maar alleen aan wie is ingelogd.

    Klusdossiers en klantfoto's horen niet op een openbaar adres te staan, dus
    ze gaan niet als statisch bestand de deur uit maar hierlangs.
    """
    wortel = Path(settings.MEDIA_ROOT).resolve()
    # Zonder deze controle haalt ../../.env het hele bestand met de secret key op.
    volledig = (wortel / pad).resolve()
    if not volledig.is_relative_to(wortel) or not volledig.is_file():
        raise Http404

    hoofdbijlage = Bijlage.objects.filter(bestand=pad).first()
    # Ook het voorbeeldplaatje van een afgeschermd bestand: van een pdf-offerte
    # is de eerste pagina met de prijzen precies wat er in de thumbnail staat.
    eigenaar_bijlage = hoofdbijlage or Bijlage.objects.filter(thumbnail=pad).first()
    if eigenaar_bijlage and not eigenaar_bijlage.mag_zien(request.user):
        raise Http404
    # Een bijlage-bestand zonder regel in de database is van een verwijderde
    # bijlage: dat bestaat niet meer, ook al staat het nog op de schijf
    # (van vóór 03-10-2026, B2). Profielfoto's hebben geen regel en vallen
    # hier dus niet onder.
    if eigenaar_bijlage is None and pad.startswith(("bijlagen/", "thumbnails/", "reels/")):
        raise Http404
    # inline, niet attachment: een pdf moet in de browser te bekijken zijn
    # zonder eerst gedownload te worden. naam blijft gezet zodat "bewaren als"
    # in de browser een leesbare naam voorstelt in plaats van de opslag-uuid.
    #
    # Alleen voor het hoofdbestand, niet voor een thumbnail: een
    # documentthumbnail is altijd een jpg, ook van een pdf. Zonder deze knip
    # stuurt FileResponse voor zo'n thumbnail de originele .pdf-naam mee,
    # leidt daar Content-Type: application/pdf uit af terwijl de bytes een
    # jpeg zijn, en laten sommige mobiele browsers het plaatje dan leeg.
    naam = hoofdbijlage.originele_naam if hoofdbijlage and not hoofdbijlage.is_foto else None

    # Alleen foto's en pdf's mag de browser zelf openen; de rest gaat als
    # download, met een neutraal type, zodat een .html of .svg nooit als
    # pagina van deze site draait (zie bestandstypen). Tegelijk een
    # Content-Security-Policy die script en alles van buiten verbiedt. Niet
    # bij een pdf: met "sandbox" weigert Chrome zijn eigen pdf-viewer, en die
    # draait toch al los van onze pagina.
    tonen = bestandstypen.inline(pad)
    if settings.GEBRUIK_X_ACCEL:
        # nginx levert het bestand uit; Django doet alleen de rechtencontrole.
        antwoord = HttpResponse()
        antwoord["X-Accel-Redirect"] = f"{settings.MEDIA_INTERN_PAD}{pad}"
        if tonen:
            del antwoord["Content-Type"]
        else:
            antwoord["Content-Type"] = "application/octet-stream"
        if naam or not tonen:
            soort = "inline" if tonen else "attachment"
            antwoord["Content-Disposition"] = f'{soort}; filename="{_veilige_bestandsnaam(naam or Path(pad).name)}"'
    elif tonen:
        antwoord = FileResponse(volledig.open("rb"), as_attachment=False, filename=naam)
    else:
        antwoord = FileResponse(
            volledig.open("rb"),
            as_attachment=True,
            filename=naam or Path(pad).name,
            content_type="application/octet-stream",
        )
    if bestandstypen.suffix(pad) != ".pdf":
        antwoord["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; sandbox"
    # De opslagnamen zijn uuid's: een bestand op dit adres verandert nooit.
    # Een dag in de browser bewaren scheelt bij een chat vol foto's honderden
    # verzoeken per keer openen (stresstest 17-11-2026). "private": nooit in
    # een gedeelde cache, en na een dag vraagt de browser het opnieuw, dus
    # een afgeschermd document is hooguit een dag nog bij wie het al zag.
    antwoord["Cache-Control"] = "private, max-age=86400"
    return antwoord


def _veilige_bestandsnaam(naam):
    """Voor de Content-Disposition met de hand (de nginx-route): geen
    aanhalingstekens of regeleinden die de header openbreken."""
    return "".join(teken for teken in naam if teken not in '"\\\r\n') or "bestand"


@login_required
def fotos(request):
    """Foto's: alle foto's op één hoop, met een dropdown om op klus te filteren.

    Documenten staan hier niet meer bij — die zie je op het klusdossier zelf
    (klussen/klus_detail.html) of bij het uurblok waar ze aan hangen."""
    zoek = request.GET.get("q", "").strip()
    klus_pk = request.GET.get("klus", "").strip()
    # "algemeen" is geen klus-pk maar het aparte filter voor foto's zonder klus
    # (de fotodropbox) — elke andere onbekende waarde valt terug op "alle klussen".
    # len < 10: een getal dat te groot is voor de database gaf een foutpagina (B7)
    if klus_pk not in ("", "algemeen") and not (klus_pk.isdigit() and len(klus_pk) < 10):
        klus_pk = ""
    scope = request.GET.get("scope", "altijd")
    if scope not in ("actief", "inactief", "altijd"):
        scope = "altijd"
    # Tweede pillenrij in de kiezer: Aanleg/Onderhoud. Net als de scope
    # staat hij standaard nergens op ("altijd") — dan tonen we beide soorten.
    soort = request.GET.get("soort", "altijd")
    if soort not in Klus.Soort.values:
        soort = "altijd"

    context = {
        "zoek": zoek,
        "klus_pk": klus_pk,
        "scope": scope,
        "soort": soort,
        "klussen": Klus.objects.all(),  # Meta.ordering = ["-actief", "naam"]
        "alleen_fotos": True,
        # Sta je al op een klus gefilterd, dan staat de uploaddialoog daar vast
        # op — anders is "Algemeen" (leeg) de standaard.
        "formulier": AlleenFotosForm(initial={"klus": klus_pk} if klus_pk.isdigit() else None),
        "upload_url": reverse("bijlage_toevoegen"),
        "terug": request.get_full_path(),
    }

    bijlagen = (
        Bijlage.objects.zichtbaar_voor(request.user)
        .select_related("toegevoegd_door", "klus")
        .order_by("-datum", "-toegevoegd_op")
    )
    if zoek:
        # Zelfde belofte als de placeholder in de zoekbalk: "omschrijving, klus
        # of adres" — dus ook de klus waar de foto aan hangt doorzoeken, niet
        # alleen de foto's eigen toelichting/bestandsnaam.
        bijlagen = bijlagen.filter(
            Q(toelichting__icontains=zoek)
            | Q(originele_naam__icontains=zoek)
            | Q(klus__naam__icontains=zoek)
            | Q(klus__adres__icontains=zoek)
            | Q(klus__plaats__icontains=zoek)
        )
    # Een specifieke klus (of "algemeen") kiezen wint van de scope-pil: je
    # vroeg expliciet om die foto's, ook als de klus niet in die scope valt.
    if klus_pk == "algemeen":
        bijlagen = bijlagen.filter(klus__isnull=True)
    elif klus_pk:
        bijlagen = bijlagen.filter(klus_id=klus_pk)
    else:
        if scope == "actief":
            bijlagen = bijlagen.filter(klus__actief=True)
        elif scope == "inactief":
            bijlagen = bijlagen.filter(klus__actief=False)
        if soort != "altijd":
            bijlagen = bijlagen.filter(klus__soort=soort)
    context["foto_posts"], context["meer_url"] = _fotos_tot(request, bijlagen.filter(soort=Bijlage.Soort.FOTO))
    return render(request, "klussen/fotos.html", context)


# Hoeveel foto's Foto's per keer laat zien. Eerst stonden ze er allemaal: na
# een paar jaar ~3.000 foto's en 5 MB HTML in één keer op een telefoon
# (stresstest 03-10-2026, B18).
FOTOS_PER_KEER = 120


def _fotos_tot(request, fotos):
    """(posts, url voor "Meer laden" of None). ?tot= zegt hoeveel er al
    getoond werden; "Meer laden" laadt dezelfde pagina met er een stapel
    bij, en springt naar de eerste nieuwe post (#post-<pk>). Een post (een
    upload van meerdere foto's) wordt nooit doorgeknipt."""
    tot = request.GET.get("tot", "")
    tot = min(int(tot), 100_000) if tot.isdigit() and len(tot) < 7 and int(tot) > 0 else FOTOS_PER_KEER
    rijen = list(fotos[: tot + 1])
    volgende = rijen[tot] if len(rijen) > tot else None
    rijen = rijen[:tot]
    if volgende and rijen and rijen[-1].batch and volgende.batch == rijen[-1].batch:
        rest = list(fotos.filter(batch=rijen[-1].batch).exclude(pk__in=[rij.pk for rij in rijen]))
        rijen += rest
        tot += len(rest)
        volgende = next(iter(fotos[tot : tot + 1]), None)
    if not volgende:
        return groepeer_in_posts(rijen), None
    parameters = request.GET.copy()
    parameters["tot"] = tot + FOTOS_PER_KEER
    return groepeer_in_posts(rijen), f"?{parameters.urlencode()}#post-{volgende.pk}"


def _lege_melding(soort, scope):
    """Wat er staat als het filter niets oplevert.

    Niet "Nog geen klussen": dat is onwaar zodra er wel klussen zijn maar niet
    in dit filter, en dan lijkt het alsof er niets bestaat in plaats van dat je
    te ver hebt gefilterd.
    """
    staat = {"actief": "lopende", "afgerond": "afgeronde"}[scope]
    soortnaam = Klus.Soort(soort).label.lower()
    return f"Geen {staat} klussen van de soort {soortnaam}."


@login_required
def klus_lijst(request):
    """Overzicht van klussen, met één filterrij van twee gelijkwaardige groepen:

        [ Aanleg | Onderhoud | Van Ee ]   [ Actief | Afgerond ]
             soort = ritme             scope = staat

    Geen "Alles" in een van beide groepen: eenmalige klussen en
    onderhoudsadressen lopen nooit door elkaar, en een lijst die lopende en
    afgeronde klussen mengt had geen gebruiker. Standaard staat Aanleg +
    Actief aan.

    Twee assen, dus twee groepen met dezelfde vorm naast elkaar — niet het ene
    filter onder het andere. Hier stond eerst een klus-kiezer met daarin
    verstopt nog een pillenrij Alle/Actief/Niet actief. Dat waren twee filters
    onder elkaar zonder dat het ene onder het andere hing, en erger nog: de
    stand van dat tweede filter was niet te zien. De lijst toonde standaard
    alleen actieve klussen terwijl niets op het scherm dat vertelde.

    De kiezer zelf is hier weg. Op de Galerij doet hij echt iets — foto's
    filteren op klus — maar op een lijst van klussen levert "kies één klus" een
    lijst van één klus op, terwijl je die klus in de lijst eronder gewoon kunt
    aantikken en de zoekbalk hem al op naam vindt. Wat er wél in zat, de staat
    van een klus, staat nu als eigen groep in beeld.

    De soort is de primaire as: SPEC §1 zegt dat aanleg versus onderhoud bijna
    elke ontwerpkeuze bepaalt, en zodra er naast een handvol eenmalige klussen
    tientallen onderhoudsadressen staan, verzuipen die eerste in een lijst die
    alleen op naam sorteert (Meta.ordering = ["-actief", "naam"]).

    Iedereen die inlogt ziet alle klussen: er is geen "toegewezen aan"-veld op
    Klus (dat loopt via Uurblok, per werkdag), dus een medewerker moet elke
    klus kunnen openen om er een foto aan te hangen, ook eentje waar hij
    vandaag niet op staat.
    """
    zoek = request.GET.get("q", "").strip()
    # Altijd één soort: een lege of onbekende waarde valt terug op aanleg,
    # de eerste pil.
    soort = request.GET.get("soort", "").strip()
    if soort not in Klus.Soort.values:
        soort = Klus.Soort.AANLEG
    # "actief" is de standaard: je kijkt bijna altijd naar wat er loopt.
    scope = request.GET.get("scope", "actief")
    if scope not in ("actief", "afgerond"):
        scope = "actief"

    klussen = Klus.objects.filter(soort=soort, actief=(scope == "actief"))
    # Twee filters voor de eigenaar, om te zien wat er nog te factureren
    # valt: wel of niet gefactureerd, en op welke klussen er sinds een datum
    # uren zijn geschreven. Een medewerker heeft ze niet, ook niet via de url.
    factuur, sinds = "", None
    if request.user.is_eigenaar:
        factuur = request.GET.get("factuur", "")
        if factuur not in ("ja", "nee"):
            factuur = ""
        if factuur:
            klussen = klussen.filter(gefactureerd=(factuur == "ja"))
        try:
            sinds = date.fromisoformat(request.GET.get("sinds", ""))
        except ValueError:
            sinds = None
        if sinds:
            from uren.models import Uurblok

            klussen = klussen.filter(
                pk__in=Uurblok.objects.filter(datum__gte=sinds, medewerker__verborgen=False).values("klus_id")
            )
    if zoek:
        klussen = klussen.filter(
            Q(naam__icontains=zoek) | Q(adres__icontains=zoek) | Q(plaats__icontains=zoek)
        )
    # Zelfde gewaaierde voorproefje als op het startscherm en het foto's-scherm.
    # De prefetch hoort erbij: zonder to_attr haalt items_voor_stapel() de
    # bijlagen per klus apart op en wordt een lijst van tien klussen elf queries.
    # Alleen voor Aanleg en Van Ee; Onderhoud blijft op naam.
    if soort in volgorde.MET_BEGIN:
        klussen = volgorde.met_begin(klussen)
    klussen = list(
        klussen.prefetch_related(
            Prefetch(
                "bijlagen",
                queryset=Bijlage.objects.zichtbaar_voor(request.user).order_by("-datum", "-toegevoegd_op"),
                to_attr="voorbeeld_bijlagen",
            )
        )
    )
    # Aanleg en Van Ee op hun begin in de werkplanning; wat loopt van vroeg
    # naar laat, wat klaar is met de laatste bovenaan. Onderhoud heeft geen
    # begin en blijft op naam (Meta.ordering). Zie klussen/volgorde.py.
    if soort in volgorde.MET_BEGIN:
        klussen = volgorde.op_begin(klussen, nieuwste_eerst=(scope == "afgerond"))
    for klus in klussen:
        klus.voorbeeld_items, klus.voorbeeld_meer = voorbeeld.items_voor_stapel(klus)
    # Het groene rondje: gemiste notities op de klussen waar jij bij hoort.
    gesprek.zet_tellers(request.user, klussen)
    return render(
        request,
        "klussen/klussen.html",
        {
            "klussen": klussen,
            "zoek": zoek,
            "scope": scope,
            "soort": soort,
            # Uit Klus.Soort, zodat de pillen meebewegen als die labels ooit
            # veranderen (zoals "Aanleg" → "Eenmalig" → "Aanleg" al gebeurd is).
            "soort_keuzes": Klus.Soort.choices,
            # Twee groepen met dezelfde vorm, zodat ze naast elkaar als twee
            # assen lezen en niet als één lijst keuzes.
            "scope_keuzes": [("actief", "Actief"), ("afgerond", "Afgerond")],
            # Voor de lege staat. "Nog geen klussen" is onwaar zodra er wel
            # klussen zijn maar niet in dit filter; dan lijkt het alsof er niets
            # bestaat. Hier staat dus welke twee knoppen niets opleverden.
            "lege_melding": (
                "Geen klussen met deze filters." if factuur or sinds else _lege_melding(soort, scope)
            ),
            "factuur": factuur,
            "factuur_keuzes": [("", "Alles"), ("nee", "Niet gefactureerd"), ("ja", "Gefactureerd")],
            "sinds": sinds,
        },
    )


@login_required
def klus_detail(request, pk):
    """Klusdossier: kerngegevens, wie eraan gewerkt heeft, foto's en documenten.

    Een medewerker ziet het volledige dossier (SPEC §2) — ook de uren van
    collega's, want "wie op welke klus heeft gewerkt" is precies wat dit
    scherm moet laten zien. Zijn eigen urenoverzicht blijft een ander scherm.
    """
    klus = get_object_or_404(
        Klus.objects.prefetch_related(
            Prefetch(
                "bijlagen",
                queryset=Bijlage.objects.zichtbaar_voor(request.user).order_by("-datum", "-toegevoegd_op"),
                to_attr="voorbeeld_bijlagen",
            )
        ),
        pk=pk,
    )
    # Zelfde gewaaierde voorproefje als op de klussenlijst, nu als hero
    # bovenaan het dossier. Daar moet de vorm altijd kloppen — dus opgevuld
    # tot precies 3 lagen met lege plekken vooraan (achter de echte inhoud),
    # in plaats van het aantal lagen te laten meebewegen met wat er in de
    # klus zit. Zie klussen/_klushero.html.
    klus.voorbeeld_items, klus.voorbeeld_meer = voorbeeld.items_voor_stapel(klus)
    klus.hero_items = [None] * (3 - len(klus.voorbeeld_items)) + klus.voorbeeld_items
    # Een bestand dat voor anderen is afgeschermd (de offerte met prijzen)
    # valt hier gewoon weg: zie Bijlage.zichtbaar_voor.
    bijlagen = (
        klus.bijlagen.zichtbaar_voor(request.user)
        .select_related("toegevoegd_door")
        .prefetch_related("zichtbaar_voor")
        .order_by("-toegevoegd_op")
    )
    # Het volledige dossier mag iedereen zien, de uren van je collega's niet:
    # "een medewerker ziet alleen zijn eigen uren, maar wél het volledige
    # klusdossier" (SPEC §2). Wie op een klus heeft gewerkt is de vraag van
    # contractpunt 4 en dus van de eigenaar; een medewerker houdt hier zijn
    # eigen regel over.
    gewerkt = totalen.per_medewerker_op_klus(klus)
    alleen_eigen_uren = not request.user.is_eigenaar
    if alleen_eigen_uren:
        gewerkt = [rij for rij in gewerkt if rij["medewerker"] == request.user]
    # Kom je hier vanuit het startscherm, de werkplanning of het weekoverzicht
    # (?terug=...), dan brengt het terugpijltje je daar weer; anders naar de
    # klussenlijst.
    terugpijl = _terugpijl(request)
    betrokkenen = gesprek.zichtbare_betrokkenen(klus)
    # De chat staat op een eigen scherm (klussen/chat.py); hier een kaartje
    # met de laatste berichten en hoeveel je er nog niet zag.
    laatste_berichten = list(
        klus.notities.select_related("geschreven_door")
        .prefetch_related(Prefetch("fotos", queryset=Bijlage.objects.zichtbaar_voor(request.user)))
        .order_by("-geschreven_op", "-pk")[:3]
    )[::-1]
    for bericht in laatste_berichten:
        bericht.naam = gesprek.schrijversnaam(bericht.geschreven_door)
        bericht.aantal_fotos = len(bericht.fotos.all())
    ongelezen = gesprek.ongelezen_per_klus(request.user, [klus.pk]).get(klus.pk, 0)
    return render(
        request,
        "klussen/klus_detail.html",
        {
            "klus": klus,
            "betrokkenen": betrokkenen,
            "doe_ik_mee": klus.betrokkenen.filter(pk=request.user.pk).exists(),
            # Al betrokken via inzet, uren of de chat: dan geen "Meedoen"-knop,
            # want je krijgt de meldingen al.
            "ik_hoor_erbij": any(persoon.pk == request.user.pk for persoon in betrokkenen),
            "gewerkt": gewerkt,
            "alleen_eigen_uren": alleen_eigen_uren,
            "totaal": totalen.totaal_van(gewerkt),
            "foto_posts": groepeer_in_posts(los for los in bijlagen if los.is_foto),
            "document_bijlagen": [los for los in bijlagen if not los.is_foto],
            "laatste_berichten": laatste_berichten,
            "aantal_berichten": klus.notities.count(),
            "ongelezen": ongelezen,
            "formulier": BijlageForm(),
            # De dialoog achter het slotje alleen in de pagina als er iets te
            # wijzigen valt: hij noemt alle medewerkers bij naam, en een
            # medewerker zonder eigen document hoeft die lijst niet te zien.
            "zichtbaarheid_formulier": ZichtbaarheidForm(prefix="zicht")
            if any(los.mag_verwijderen(request.user) for los in bijlagen if not los.is_foto)
            else None,
            "publicaties": klus.publicaties.prefetch_related("fotos__bijlage") if request.user.is_eigenaar else [],
            "foto_formulier": KlusFotoForm(),
            "upload_url": reverse("bijlage_toevoegen"),
            "terug": request.get_full_path(),
            "terugpijl": terugpijl,
        },
    )


@login_required
@require_POST
def klus_meedoen(request, pk):
    """Zelf meedoen met een klus, of er weer mee stoppen (fase 2). Je komt
    dan bij de betrokkenen: de klus staat bij Jouw klussen op het
    startscherm, bovenaan bij uren schrijven, en je krijgt de meldingen van
    het gesprek. Alleen voor een lopende klus; stoppen mag altijd."""
    klus = get_object_or_404(Klus, pk=pk)
    if request.POST.get("doe") == "stop":
        klus.betrokkenen.remove(request.user)
        messages.success(request, f"Je doet niet meer mee met {klus.naam}.")
    elif klus.actief:
        klus.betrokkenen.add(request.user)
        messages.success(request, f"Je doet mee met {klus.naam}. Hij staat nu bij jouw klussen.")
    return redirect(_met_terug(klus.get_absolute_url(), _terugpijl(request)))


@alleen_eigenaar
def klus_uren_export(request, pk):
    """De uren van dit klusdossier als Excel-bestand, per medewerker.

    Zelfde bestandsvorm als de maandelijkse boekhoud-export
    (uren.views.urenexport), nu gefilterd op één klus in plaats van een
    periode.

    Alleen de eigenaar: dit bestand bevat de uren van álle medewerkers op deze
    klus, en die mag een medewerker niet inzien (SPEC §2). Op het dossier zelf
    ziet hij daarom ook alleen zijn eigen regel — zie klus_detail.
    """
    from uren.models import Uurblok

    klus = get_object_or_404(Klus, pk=pk)
    blokken = list(
        Uurblok.objects.filter(klus=klus)
        # "klus" erbij: het werkboek leest per regel naam en adres van de
        # klus, en dat was één databasevraag per uurblok (B19).
        .select_related("medewerker", "klus")
        .order_by(
            "medewerker__first_name", "medewerker__last_name", "medewerker__username", "datum", "begintijd"
        )
    )
    boek = uren_export.werkboek_bouwen(blokken, f"Uren {klus.naam}")
    antwoord = HttpResponse(
        uren_export.werkboek_als_bytes(boek),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )
    antwoord["Content-Disposition"] = f'attachment; filename="uren-{slugify(klus.naam)}.xlsx"'
    return antwoord


def plan_werkdagen(klus, aantal):
    """Startdatum + aantal werkdagen: de klus op de werkplanning, waar je hem
    daarna verschuift of aanvult. Alleen de klus, niet wie er heen gaat: dat
    plan je zelf in.

    Bij een bestaande klus vult dit alleen aan: een dag die al gepland staat
    blijft zoals hij is (met zijn notitie), en niets wordt weggehaald. Stil
    planning overschrijven is erger dan een dag te veel, en die haal je in de
    werkplanning met één tik weg. Geeft (bijgekomen dagen, dagen die er al
    stonden) terug."""
    if not aantal or not klus.startdatum:
        return [], []
    dagen = bezetting.werkdagen_vanaf(klus.startdatum, aantal)
    al = set(Klusdag.objects.filter(klus=klus, datum__in=dagen).values_list("datum", flat=True))
    nieuw = [dag for dag in dagen if dag not in al]
    Klusdag.objects.bulk_create([Klusdag(klus=klus, datum=dag) for dag in nieuw])
    return nieuw, sorted(al)


def _dagen(dagen):
    tekst = f"{len(dagen)} werkdag{'en' if len(dagen) > 1 else ''}"
    if len(dagen) == 1:
        return f"{tekst} ({date_format(dagen[0], 'D j b')})"
    return f"{tekst} ({date_format(dagen[0], 'D j b')} t/m {date_format(dagen[-1], 'D j b')})"


@alleen_eigenaar
def klus_nieuw(request):
    terugpijl = _terugpijl(request)
    # ?soort= uit de knop op het klussenoverzicht: de klus staat dan al op het
    # filter waar je vandaan kwam.
    soort = request.GET.get("soort")
    begin = {"soort": soort} if soort in Klus.Soort.values else {}
    # ?opdrachtgever= uit "Nieuwe klus voor deze klant" op de klantkaart.
    if request.GET.get("opdrachtgever", "").strip():
        begin["opdrachtgever"] = request.GET["opdrachtgever"].strip()[:120]
    formulier = KlusForm(request.POST or None, initial=begin or None)
    # Eén formulier op de pagina, twee Django-formulieren erachter: bestanden
    # kiezen is optioneel (zie NieuweKlusBijlagenForm), dus die mogen de klus
    # zelf nooit blokkeren.
    bijlagenformulier = NieuweKlusBijlagenForm(
        request.POST or None,
        zonder_lege_bestanden(request, "bestanden", "documenten") if request.method == "POST" else None,
    )
    if request.method == "POST" and formulier.is_valid() and bijlagenformulier.is_valid():
        klus = formulier.save(commit=False)
        with transaction.atomic():
            request.user.vergrendel()
            # Dezelfde klus een paar seconden geleden aangemaakt: een dubbele
            # tik op Opslaan. Daarheen in plaats van een tweede (B16).
            zojuist = Klus.objects.filter(
                naam=klus.naam, opdrachtgever=klus.opdrachtgever, adres=klus.adres,
                aangemaakt_op__gte=timezone.now() - DUBBEL_BINNEN,
            ).first()
            if zojuist:
                return redirect(_met_terug(zojuist.get_absolute_url(), terugpijl))
            # Niet via het formulier: de kleur wordt hier bepaald, niet met de
            # hand gekozen (klussen.kleuren.volgende_kleur), en dat moet ook
            # gelden als iemand het verborgen veld zelf zou aanpassen.
            klus.kleur = kleuren.volgende_kleur()
            klus.save()
            formulier.save_m2m()
            ingepland, _ = plan_werkdagen(klus, formulier.cleaned_data.get("aantal_werkdagen"))

        datum = bijlagenformulier.cleaned_data["datum"] or timezone.localdate()
        toelichting = bijlagenformulier.cleaned_data["toelichting"]

        # Twee velden, twee bestemmingen (zie NieuweKlusBijlagenForm): het ene
        # wordt een foto in het raster, het andere een document in de
        # documentenlijst — ook als dat document een gefotografeerde tekening
        # is. Wat in het fotoveld zit maar geen foto is (een offerte in het
        # verkeerde vakje) schuift mee naar de documenten in plaats van
        # geweigerd te worden: de klus staat op dit punt al, dus weigeren
        # betekent dat de offerte weg is en Maarten 'm opnieuw moet zoeken.
        fotos, documenten = [], list(bijlagenformulier.cleaned_data["documenten"])
        for bestand in bijlagenformulier.cleaned_data["bestanden"]:
            if afbeeldingen.lijkt_afbeelding(bestand.name):
                fotos.append(bestand)
            else:
                documenten.append(bestand)
                messages.info(request, f"{bestand.name} staat bij de documenten.")

        for stapel, als_document in ((fotos, False), (documenten, True)):
            # Eigen batch per stapel: het fotoraster groepeert een upload van
            # meerdere bestanden als één post, en de documenten horen daar niet
            # bij te zitten.
            batch = batch_van_upload(stapel)
            for bestand in stapel:
                try:
                    bijlage = bewaar_bijlage(
                        bestand, datum, toelichting, klus, None, request.user, batch, als_document
                    )
                    # Alleen de documenten afschermen, zie bijlage_toevoegen.
                    if als_document and bijlagenformulier.cleaned_data["zichtbaar_voor"]:
                        bijlage.zichtbaar_voor.set(bijlagenformulier.cleaned_data["zichtbaar_voor"])
                except afbeeldingen.BestandNietLeesbaar as probleem:
                    # De klus staat er al; alleen het ene bestand mislukt, niet de rest.
                    messages.error(request, f"{bestand.name}: {probleem}")

        if ingepland:
            messages.success(
                request,
                f"Klus '{klus.naam}' aangemaakt en {len(ingepland)} werkdag{'en' if len(ingepland) > 1 else ''} "
                f"ingepland: {date_format(ingepland[0], 'D j b')} t/m {date_format(ingepland[-1], 'D j b')}.",
            )
        else:
            messages.success(request, f"Klus '{klus.naam}' aangemaakt.")
        # Begonnen vanaf de werkplanning? Dan brengt het pijltje op de nieuwe
        # klus je daar ook weer terug.
        return redirect(_met_terug(klus.get_absolute_url(), terugpijl))
    return render(
        request,
        "klussen/klus_form.html",
        {
            "formulier": formulier,
            "standaard_afspraak": STANDAARD_AFSPRAAK_JSON,
            "bijlagenformulier": bijlagenformulier,
            "nieuw": True,
            "terugpijl": terugpijl or reverse("klussen"),
            "opdrachtgevers": opdrachtgevers.bekende_opdrachtgevers(),
        },
    )


@alleen_eigenaar
@require_POST
def klus_verwijderen(request, pk):
    """De knop onderaan Klus bewerken (Maarten, 09-12-2026): een klus die per
    ongeluk of dubbel is aangemaakt helemaal weghalen, met zijn foto's,
    documenten, notities en werkplanning.

    Niet als er uren op geschreven zijn. Die uren zijn gewerkt en horen in het
    urenoverzicht voor de boekhouder; ze stilletjes mee laten gaan zou het
    loon van een medewerker veranderen (Uurblok.klus is daarom PROTECT). Zo'n
    klus zet je op afgerond; dan verdwijnt hij ook uit de lijst."""
    klus = get_object_or_404(Klus, pk=pk)
    if klus.uurblokken.exists():
        messages.error(
            request,
            "Op deze klus zijn uren geschreven, dus hij kan niet weg. "
            "Zet hem op afgerond: dan staat hij niet meer tussen de lopende klussen.",
        )
        return redirect(reverse("klus_bewerken", args=[klus.pk]))
    naam = klus.naam
    with transaction.atomic():
        # Via de bijlagen zelf, zodat post_delete ook de bestanden van de
        # schijf haalt (dat doet de CASCADE van Klus ook, maar zo staat het er).
        for bijlage in klus.bijlagen.all():
            bijlage.delete()
        klus.delete()
    messages.success(request, f"{naam} is verwijderd.")
    return redirect("klussen")


@alleen_eigenaar
def klus_bewerken(request, pk):
    klus = get_object_or_404(Klus, pk=pk)
    # Terug naar de klus, en die weet dan nog waar je vóór de klus was.
    terug_naar_klus = _met_terug(klus.get_absolute_url(), _terugpijl(request))
    formulier = KlusForm(request.POST or None, instance=klus)
    if request.method == "POST" and formulier.is_valid():
        with transaction.atomic():
            formulier.save()
            nieuw, al = plan_werkdagen(klus, formulier.cleaned_data.get("aantal_werkdagen"))
        if nieuw:
            melding = f"Opgeslagen en {_dagen(nieuw)} ingepland."
            if al:
                melding += f" {len(al)} stond{'en' if len(al) > 1 else ''} er al."
            messages.success(request, melding)
        elif al:
            messages.success(request, "Opgeslagen. Die werkdagen stonden al op de werkplanning.")
        else:
            messages.success(request, "Opgeslagen.")
        return redirect(terug_naar_klus)
    return render(
        request,
        "klussen/klus_form.html",
        {
            "formulier": formulier,
            "standaard_afspraak": STANDAARD_AFSPRAAK_JSON,
            "klus": klus,
            "nieuw": False,
            "terugpijl": terug_naar_klus,
            "geplande_dagen": klus.klusdagen.count(),
            "heeft_uren": klus.uurblokken.exists(),
            # Zonder deze klus zelf: anders waarschuwt het formulier bij het
            # bewerken dat er op dit adres al een klus staat — namelijk deze.
            "opdrachtgevers": opdrachtgevers.bekende_opdrachtgevers(uitgezonderd=klus),
        },
    )
