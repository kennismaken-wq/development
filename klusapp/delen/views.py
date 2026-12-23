import re
import tempfile
import zipfile
from itertools import groupby
from urllib.parse import quote, unquote, urlencode, urlsplit

from django.contrib import messages
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404, HttpResponse, JsonResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_GET, require_POST

from klussen.models import Bijlage, Klus
from medewerkers.rechten import alleen_eigenaar

from . import beelden, reel
from .models import Publicatie, PublicatieFoto


# Zoveel foto's staan er hoogstens op de tijdlijn; oudere kies je in Media.
TIJDLIJN_MAX = 300


def _kiesbaar(klus, soort, publicatie=None):
    """Waaruit je kunt kiezen: de foto's van de klus. Zonder klus voor een
    post alle foto's, maar voor een klant alleen de losse: die krijgt niet
    per ongeluk de tuin van een ander. Wat er al in zit blijft kiesbaar."""
    fotos = Bijlage.objects.filter(soort=Bijlage.Soort.FOTO)
    if not klus and soort == Publicatie.Soort.SOCIAL:
        return fotos
    bron = Q(klus=klus) if klus else Q(klus__isnull=True)
    if publicatie:
        bron |= Q(pk__in=publicatie.fotos.values("bijlage"))
    return fotos.filter(bron)


def _tijdlijn(kiesbaar, gekozen):
    """De foto's per dag, nieuwste dag eerst."""
    rij = list(kiesbaar.order_by("-datum", "-toegevoegd_op", "-pk")[:TIJDLIJN_MAX])
    rij += kiesbaar.filter(pk__in=gekozen).exclude(pk__in=[foto.pk for foto in rij])
    fotos = sorted(rij, key=_op_tijd, reverse=True)
    for foto in fotos:
        foto.gekozen = foto.pk in gekozen
    return [{"datum": dag, "fotos": list(rij)} for dag, rij in groupby(fotos, key=lambda f: f.datum)]


def _op_tijd(bijlage):
    return (bijlage.datum, bijlage.toegevoegd_op, bijlage.pk)


def _gekozen_fotos(request, kiesbaar):
    """De aangevinkte foto's, oudste eerst: zo loopt het van voor naar na.
    Alleen uit wat er te kiezen was, wat er ook in het formulier staat."""
    pks = [int(pk) for pk in request.POST.getlist("foto") if pk.isdigit() and len(pk) < 10]
    return list(kiesbaar.filter(pk__in=pks).order_by("datum", "toegevoegd_op", "pk"))


def _aantal_klopt(request, aantal, soort):
    maximum = Publicatie.MAX_FOTOS[soort]
    if not aantal:
        messages.error(request, "Kies eerst een of meer foto's.")
    elif aantal > maximum:
        messages.error(request, f"Je koos {aantal} foto's. Hier passen er hoogstens {maximum} in.")
    else:
        return True
    return False


def _maak(request, klus, soort, fotos):
    with transaction.atomic():
        nieuw = Publicatie.objects.create(klus=klus, soort=soort, gemaakt_door=request.user)
        PublicatieFoto.objects.bulk_create(
            PublicatieFoto(publicatie=nieuw, bijlage=foto, volgorde=nummer) for nummer, foto in enumerate(fotos)
        )
    return nieuw


@alleen_eigenaar
@require_GET
def overzicht(request):
    """Alles wat gedeeld is of nog klaarstaat, ook wat bij geen klus hoort."""
    return render(
        request,
        "delen/overzicht.html",
        {"publicaties": Publicatie.objects.select_related("klus").prefetch_related("fotos__bijlage")[:200]},
    )


@alleen_eigenaar
@require_POST
def vanaf_foto(request):
    """De deelknop in de foto-overlay (klussen/_fotopopup.html): naar stap 1
    met deze foto al gekozen, ook als hij bij geen klus hoort. De overlay
    kent alleen het adres van de foto."""
    wortel = reverse("media_bestand", args=["x"])[:-1]
    pad = unquote(urlsplit(request.POST.get("src", "")).path).removeprefix(wortel)
    foto = get_object_or_404(Bijlage, bestand=pad, soort=Bijlage.Soort.FOTO)
    soort = request.POST.get("soort")
    if soort not in Publicatie.Soort.values:
        soort = Publicatie.Soort.SOCIAL
    adres = reverse("publicatie_nieuw", args=[foto.klus_id]) if foto.klus_id else reverse("publicatie_nieuw_los")
    return redirect(f"{adres}?{urlencode({'soort': soort, 'foto': foto.pk})}")


@alleen_eigenaar
def kiezen(request, klus_pk=None):
    """Stap 1: foto's kiezen op de tijdlijn. "Maak nieuwe post" op Media
    (klussen/fotos.html) stuurt de keuze hier meteen heen, zonder klus."""
    klus = get_object_or_404(Klus, pk=klus_pk) if klus_pk else None
    soort = request.POST.get("soort") or request.GET.get("soort")
    if soort not in Publicatie.Soort.values:
        soort = Publicatie.Soort.KLANT.value
    kiesbaar = _kiesbaar(klus, soort)
    vooraf = request.GET.get("foto", "")
    aangevinkt = {int(vooraf)} if vooraf.isdecimal() and len(vooraf) < 10 else set()
    if request.method == "POST":
        gekozen = _gekozen_fotos(request, kiesbaar)
        aangevinkt = {foto.pk for foto in gekozen}
        if _aantal_klopt(request, len(gekozen), soort):
            return redirect(_maak(request, klus, soort, gekozen))
    return render(
        request,
        "delen/kiezen.html",
        {
            "klus": klus,
            "soort": soort,
            "soortnaam": Publicatie.Soort(soort).label,
            "maximum": Publicatie.MAX_FOTOS[soort],
            "dagen": _tijdlijn(kiesbaar, aangevinkt),
            "terugpijl": f"{klus.get_absolute_url()}#media" if klus else reverse("fotos"),
        },
    )


@alleen_eigenaar
def fotos_wijzigen(request, pk):
    """Foto's erbij of eraf. Teksten van foto's die blijven, blijven staan."""
    publicatie = get_object_or_404(Publicatie.objects.select_related("klus"), pk=pk)
    huidig = {foto.bijlage_id: foto for foto in publicatie.fotos.select_related("bijlage")}
    kiesbaar = _kiesbaar(publicatie.klus, publicatie.soort, publicatie)
    if request.method == "POST":
        gekozen = _gekozen_fotos(request, kiesbaar)
        if _aantal_klopt(request, len(gekozen), publicatie.soort):
            nieuw = {foto.pk for foto in gekozen}
            if nieuw != set(huidig):
                # Staat alles nog op datum, dan schuift een nieuwe foto op zijn
                # plek. Heb je zelf geschoven, dan komt hij achteraan.
                tijden = [_op_tijd(foto.bijlage) for foto in huidig.values()]
                op_tijd = tijden == sorted(tijden)
                with transaction.atomic():
                    publicatie.fotos.exclude(bijlage_id__in=nieuw).delete()
                    volgende = max((foto.volgorde for foto in huidig.values()), default=-1) + 1
                    erbij = [foto for foto in gekozen if foto.pk not in huidig]
                    PublicatieFoto.objects.bulk_create(
                        PublicatieFoto(publicatie=publicatie, bijlage=foto, volgorde=volgende + nummer)
                        for nummer, foto in enumerate(erbij)
                    )
                    if op_tijd:
                        rij = sorted(publicatie.fotos.select_related("bijlage"), key=lambda f: _op_tijd(f.bijlage))
                        for nummer, foto in enumerate(rij):
                            foto.volgorde = nummer
                        PublicatieFoto.objects.bulk_update(rij, ["volgorde"])
                    publicatie.gewijzigd()
            return redirect(publicatie)
    return render(
        request,
        "delen/kiezen.html",
        {
            "klus": publicatie.klus,
            "publicatie": publicatie,
            "soortnaam": publicatie.get_soort_display(),
            "maximum": publicatie.max_fotos,
            "dagen": _tijdlijn(kiesbaar, set(huidig)),
            "terugpijl": publicatie.terug_url,
        },
    )


def _mail_link(adres, link):
    """Opent de eigen mail van de eigenaar met de tekst klaar; de app zelf
    verstuurt niets naar de klant."""
    tekst = f"Beste klant,\r\n\r\nVia deze link bekijkt en downloadt u de foto's:\r\n{link}\r\n\r\nMet vriendelijke groet,\r\nDe Groene M"
    return f"mailto:{quote(adres, safe='@')}?subject={quote('De foto’s van uw tuin')}&body={quote(tekst)}"


@alleen_eigenaar
@require_GET
def publicatie(request, pk):
    """Stap 2 (tekst) en stap 3 (controleren, akkoord, delen)."""
    publicatie = get_object_or_404(Publicatie.objects.select_related("klus", "akkoord_door"), pk=pk)
    fotos = list(publicatie.fotos.select_related("bijlage"))
    link = request.build_absolute_uri(reverse("dossier", args=[publicatie.sleutel]))
    return render(
        request,
        "delen/publicatie.html",
        {
            "publicatie": publicatie,
            "stap": 3 if publicatie.akkoord or request.GET.get("stap") == "3" else 2,
            "fotos": fotos,
            "labels": PublicatieFoto.Label.choices,
            "reel_mag": 0 < len(fotos) <= Publicatie.MAX_FOTOS_REEL,
            "max_reel": Publicatie.MAX_FOTOS_REEL,
            "link": link,
            "mail_link": _mail_link(publicatie.klus.email if publicatie.klus else "", link),
        },
    )


def _inhoud(publicatie):
    return (
        publicatie.titel,
        publicatie.tekst,
        list(publicatie.fotos.values_list("pk", "volgorde", "label", "tekst")),
    )


def _bewaar_inhoud(request, publicatie):
    oud = _inhoud(publicatie)
    # Het titelveld staat er alleen als er al een titel was, de tekst alleen
    # bij een klant: Instagram neemt een meegestuurde tekst niet over.
    publicatie.titel = request.POST.get("titel", publicatie.titel).strip()[:80]
    publicatie.tekst = request.POST.get("tekst", publicatie.tekst).replace("\r\n", "\n").strip()[:2200]
    publicatie.save(update_fields=["titel", "tekst"])

    plek = {waarde: nummer for nummer, waarde in enumerate(request.POST.getlist("volgorde"))}
    fotos = list(publicatie.fotos.all())
    for foto in fotos:
        foto.volgorde = plek.get(str(foto.pk), len(plek) + foto.volgorde)
        label = request.POST.get(f"label-{foto.pk}", "")
        foto.label = label if label in PublicatieFoto.Label.values else ""
        foto.tekst = " ".join(request.POST.get(f"tekst-{foto.pk}", "").split())[:120]
    PublicatieFoto.objects.bulk_update(fotos, ["volgorde", "label", "tekst"])
    if _inhoud(publicatie) != oud:
        publicatie.gewijzigd()


@alleen_eigenaar
@require_POST
def opslaan(request, pk):
    """Stap 2 stuurt de teksten en de volgorde mee, stap 3 alleen een actie
    (reel of akkoord).

    Stap 2 slaat zelf op terwijl je typt (actie=vanzelf, delen.js); dan is
    het antwoord kort en zonder meldingen."""
    actie = request.POST.get("actie")
    with transaction.atomic():
        publicatie = get_object_or_404(Publicatie.objects.select_for_update(), pk=pk)
        if publicatie.akkoord:
            # Een oud tabblad: wat akkoord is, verandert niet ongemerkt.
            if actie == "vanzelf":
                return JsonResponse({"akkoord": True}, status=409)
            messages.error(request, "Hier staat al akkoord op. Kies eerst Wijzigen.")
            return redirect(publicatie)
        if "volgorde" in request.POST:
            _bewaar_inhoud(request, publicatie)

        if actie == "vanzelf":
            return JsonResponse({"ok": True})
        if actie == "reel":
            if not 0 < publicatie.fotos.count() <= Publicatie.MAX_FOTOS_REEL:
                messages.error(request, f"Een reel kan met 1 tot {Publicatie.MAX_FOTOS_REEL} foto's.")
            elif publicatie.reel_nu != Publicatie.ReelStand.BEZIG:
                reel.start(publicatie)
        elif actie == "akkoord":
            if not publicatie.fotos.exists():
                messages.error(request, "Er staan geen foto's meer in. Kies eerst foto's.")
            elif publicatie.reel_nu == Publicatie.ReelStand.BEZIG:
                messages.error(request, "De reel wordt nog gemaakt. Bekijk hem eerst en geef dan akkoord.")
            else:
                publicatie.akkoord_op = timezone.now()
                publicatie.akkoord_door = request.user
                publicatie.save(update_fields=["akkoord_op", "akkoord_door"])
                messages.success(request, "Akkoord. Je kunt het nu delen.")
    return redirect(f"{publicatie.get_absolute_url()}?stap=3")


@alleen_eigenaar
@require_POST
def intrekken(request, pk):
    """Akkoord eraf, de reel mag blijven: er is nog niets veranderd."""
    publicatie = get_object_or_404(Publicatie, pk=pk)
    Publicatie.objects.filter(pk=pk).update(akkoord_op=None, akkoord_door=None)
    if publicatie.akkoord and not publicatie.is_social:
        messages.success(request, "De link werkt niet meer tot je weer akkoord geeft.")
    return redirect(publicatie)


@alleen_eigenaar
@require_POST
def verwijderen(request, pk):
    publicatie = get_object_or_404(Publicatie.objects.select_related("klus"), pk=pk)
    klus = publicatie.klus
    publicatie.delete()
    messages.success(request, "Verwijderd. De foto's zelf staan er nog.")
    return redirect(klus or "publicaties")


# ── Bestanden ────────────────────────────────────────────────────────────


def _jpeg(inhoud):
    antwoord = HttpResponse(inhoud, content_type="image/jpeg")
    antwoord["Cache-Control"] = "private, no-cache"
    return antwoord


@alleen_eigenaar
@require_GET
def beeld(request, pk, foto_pk):
    """Het beeld zoals het op social media komt, ook als voorbeeld vooraf."""
    publicatie = get_object_or_404(Publicatie, pk=pk)
    fotos = list(publicatie.fotos.values_list("pk", flat=True))
    if foto_pk not in fotos:
        raise Http404
    try:
        dia = reel.dias_van(publicatie)[fotos.index(foto_pk)]
        return _jpeg(beelden.als_jpeg(beelden.maak_beeld(**dia)))
    except FileNotFoundError as oorzaak:
        raise Http404 from oorzaak


def _video(request, publicatie):
    """Met Range: zonder dat speelt een iPhone een video niet af."""
    if publicatie.reel_stand != Publicatie.ReelStand.KLAAR or not publicatie.reel:
        raise Http404
    try:
        bestand = publicatie.reel.open("rb")
    except FileNotFoundError as oorzaak:
        raise Http404 from oorzaak
    grootte = publicatie.reel.size
    stuk = re.fullmatch(r"bytes=(\d*)-(\d*)", request.headers.get("Range", ""))
    if stuk and any(stuk.groups()):
        van, tot = stuk.groups()
        if van:
            begin, eind = int(van), min(int(tot) if tot else grootte - 1, grootte - 1)
        else:
            begin, eind = max(grootte - int(tot), 0), grootte - 1
        if begin > eind:
            bestand.close()
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{grootte}"})

        def lees():
            with bestand:
                bestand.seek(begin)
                over = eind - begin + 1
                while over and (deel := bestand.read(min(over, 256 * 1024))):
                    over -= len(deel)
                    yield deel

        antwoord = StreamingHttpResponse(lees(), status=206, content_type="video/mp4")
        antwoord["Content-Range"] = f"bytes {begin}-{eind}/{grootte}"
        antwoord["Content-Length"] = eind - begin + 1
    else:
        antwoord = FileResponse(bestand, content_type="video/mp4")
    antwoord["Accept-Ranges"] = "bytes"
    antwoord["Cache-Control"] = "private, no-cache"
    return antwoord


@alleen_eigenaar
@require_GET
def reel_bestand(request, pk):
    return _video(request, get_object_or_404(Publicatie, pk=pk))


@alleen_eigenaar
@require_GET
def reel_stand(request, pk):
    return JsonResponse({"stand": get_object_or_404(Publicatie, pk=pk).reel_nu})


def _zip(publicatie, naam):
    """Social: de opgemaakte beelden. Klant: de foto's zelf. Plus de reel."""
    tijdelijk = tempfile.TemporaryFile()
    # Foto's en video zijn al gecomprimeerd; nog eens inpakken kost alleen tijd.
    with zipfile.ZipFile(tijdelijk, "w", zipfile.ZIP_STORED) as pak:
        for nummer, dia in enumerate(reel.dias_van(publicatie), start=1):
            try:
                if publicatie.is_social:
                    pak.writestr(f"{nummer:02}.jpg", beelden.als_jpeg(beelden.maak_beeld(**dia)))
                else:
                    achter = f"-{slugify(dia['label'])}" if dia["label"] else ""
                    pak.write(dia["pad"], f"{nummer:02}{achter}.jpg")
            except FileNotFoundError:
                continue
        if publicatie.reel_stand == Publicatie.ReelStand.KLAAR and publicatie.reel:
            with publicatie.reel.open("rb") as video:
                pak.writestr("reel.mp4", video.read())
    tijdelijk.seek(0)
    return FileResponse(tijdelijk, as_attachment=True, filename=f"{naam}.zip", content_type="application/zip")


@alleen_eigenaar
@require_GET
def download(request, pk):
    publicatie = get_object_or_404(Publicatie, pk=pk, akkoord_op__isnull=False)
    return _zip(publicatie, slugify(publicatie.titel) or "de-groene-m")


# ── Voor de klant, zonder inloggen ───────────────────────────────────────


def _openbaar(sleutel):
    return get_object_or_404(
        Publicatie, sleutel=sleutel, soort=Publicatie.Soort.KLANT, akkoord_op__isnull=False
    )


def _niet_vindbaar(antwoord):
    antwoord["X-Robots-Tag"] = "noindex, nofollow"
    antwoord["Referrer-Policy"] = "no-referrer"
    return antwoord


@require_GET
def dossier(request, sleutel):
    publicatie = _openbaar(sleutel)
    antwoord = render(
        request,
        "delen/dossier.html",
        {"publicatie": publicatie, "fotos": publicatie.fotos.select_related("bijlage")},
    )
    antwoord["Cache-Control"] = "private, no-store"
    return _niet_vindbaar(antwoord)


@require_GET
def dossier_foto(request, sleutel, foto_pk):
    foto = get_object_or_404(_openbaar(sleutel).fotos.select_related("bijlage"), pk=foto_pk)
    try:
        bestand = foto.bijlage.bestand.open("rb")
    except FileNotFoundError as oorzaak:
        raise Http404 from oorzaak
    antwoord = FileResponse(bestand, content_type="image/jpeg")
    antwoord["Cache-Control"] = "private, max-age=3600"
    return _niet_vindbaar(antwoord)


@require_GET
def dossier_video(request, sleutel):
    return _niet_vindbaar(_video(request, _openbaar(sleutel)))


@require_GET
def dossier_download(request, sleutel):
    return _niet_vindbaar(_zip(_openbaar(sleutel), "fotos-de-groene-m"))
