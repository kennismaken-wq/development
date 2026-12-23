import re
import tempfile
import zipfile
from itertools import groupby
from urllib.parse import quote, unquote, urlencode, urlsplit

from django.contrib import messages
from django.db import transaction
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


def _fotos_per_week(klus, gekozen):
    """Alle foto's van de klus, nieuwste week eerst."""
    fotos = list(klus.bijlagen.filter(soort=Bijlage.Soort.FOTO).order_by("-datum", "-toegevoegd_op"))
    for foto in fotos:
        foto.gekozen = foto.pk in gekozen
    return [
        {"week": week, "jaar": jaar, "fotos": list(rij)}
        for (jaar, week), rij in groupby(fotos, key=lambda f: f.datum.isocalendar()[:2])
    ]


def _gekozen_fotos(request, klus):
    """De aangevinkte foto's, oudste eerst: zo loopt het van voor naar na.
    Alleen foto's van deze klus, wat er ook in het formulier staat."""
    pks = [int(pk) for pk in request.POST.getlist("foto") if pk.isdigit() and len(pk) < 10]
    return list(
        klus.bijlagen.filter(soort=Bijlage.Soort.FOTO, pk__in=pks).order_by("datum", "toegevoegd_op", "pk")
    )


def _aantal_klopt(request, aantal, soort):
    maximum = Publicatie.MAX_FOTOS[soort]
    if not aantal:
        messages.error(request, "Kies eerst een of meer foto's.")
    elif aantal > maximum:
        messages.error(request, f"Je koos {aantal} foto's. Hier passen er hoogstens {maximum} in.")
    else:
        return True
    return False


@alleen_eigenaar
@require_GET
def vanaf_foto(request):
    """De deelknop in de foto-overlay (klussen/_fotopopup.html) kent alleen het
    adres van de foto. Hier zoeken we de klus erbij, met de foto aangevinkt."""
    wortel = reverse("media_bestand", args=["x"])[:-1]
    pad = unquote(urlsplit(request.GET.get("src", "")).path).removeprefix(wortel)
    foto = get_object_or_404(Bijlage, bestand=pad, soort=Bijlage.Soort.FOTO)
    if foto.klus_id is None:
        messages.error(request, "Deze foto hangt niet aan een klus. Een dossier of post maak je bij een klus.")
        return redirect("fotos")
    vraag = urlencode({"soort": request.GET.get("soort", ""), "foto": foto.pk})
    return redirect(f"{reverse('publicatie_nieuw', args=[foto.klus_id])}?{vraag}")


@alleen_eigenaar
def kiezen(request, klus_pk):
    klus = get_object_or_404(Klus, pk=klus_pk)
    soort = request.POST.get("soort") or request.GET.get("soort")
    if soort not in Publicatie.Soort.values:
        soort = Publicatie.Soort.KLANT.value
    vooraf = request.GET.get("foto", "")
    aangevinkt = {int(vooraf)} if vooraf.isdigit() and len(vooraf) < 10 else set()
    if request.method == "POST":
        gekozen = _gekozen_fotos(request, klus)
        aangevinkt = {foto.pk for foto in gekozen}
        if _aantal_klopt(request, len(gekozen), soort):
            with transaction.atomic():
                nieuw = Publicatie.objects.create(klus=klus, soort=soort, gemaakt_door=request.user)
                PublicatieFoto.objects.bulk_create(
                    PublicatieFoto(publicatie=nieuw, bijlage=foto, volgorde=nummer)
                    for nummer, foto in enumerate(gekozen)
                )
            return redirect(nieuw)
    return render(
        request,
        "delen/kiezen.html",
        {
            "klus": klus,
            "soort": soort,
            "soorten": Publicatie.Soort.choices,
            "weken": _fotos_per_week(klus, aangevinkt),
            "terugpijl": klus.get_absolute_url(),
        },
    )


@alleen_eigenaar
def fotos_wijzigen(request, pk):
    """Foto's erbij of eraf. Teksten van foto's die blijven, blijven staan."""
    publicatie = get_object_or_404(Publicatie.objects.select_related("klus"), pk=pk)
    huidig = {foto.bijlage_id: foto for foto in publicatie.fotos.all()}
    if request.method == "POST":
        gekozen = _gekozen_fotos(request, publicatie.klus)
        if _aantal_klopt(request, len(gekozen), publicatie.soort):
            nieuw = {foto.pk for foto in gekozen}
            if nieuw != set(huidig):
                with transaction.atomic():
                    publicatie.fotos.exclude(bijlage_id__in=nieuw).delete()
                    volgende = max((foto.volgorde for foto in huidig.values()), default=-1) + 1
                    erbij = [foto for foto in gekozen if foto.pk not in huidig]
                    PublicatieFoto.objects.bulk_create(
                        PublicatieFoto(publicatie=publicatie, bijlage=foto, volgorde=volgende + nummer)
                        for nummer, foto in enumerate(erbij)
                    )
                    publicatie.gewijzigd()
            return redirect(publicatie)
    return render(
        request,
        "delen/kiezen.html",
        {
            "klus": publicatie.klus,
            "publicatie": publicatie,
            "weken": _fotos_per_week(publicatie.klus, set(huidig)),
            "terugpijl": publicatie.get_absolute_url(),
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
    publicatie = get_object_or_404(Publicatie.objects.select_related("klus", "akkoord_door"), pk=pk)
    fotos = list(publicatie.fotos.select_related("bijlage"))
    link = request.build_absolute_uri(reverse("dossier", args=[publicatie.sleutel]))
    return render(
        request,
        "delen/publicatie.html",
        {
            "publicatie": publicatie,
            "klus": publicatie.klus,
            "fotos": fotos,
            "labels": PublicatieFoto.Label.choices,
            "reel_mag": 0 < len(fotos) <= Publicatie.MAX_FOTOS_REEL,
            "max_reel": Publicatie.MAX_FOTOS_REEL,
            "link": link,
            "mail_link": _mail_link(publicatie.klus.email, link),
        },
    )


def _inhoud(publicatie):
    return (
        publicatie.titel,
        publicatie.tekst,
        list(publicatie.fotos.values_list("pk", "volgorde", "label", "tekst")),
    )


@alleen_eigenaar
@require_POST
def opslaan(request, pk):
    """Opslaan, en eventueel meteen een reel maken of akkoord geven."""
    actie = request.POST.get("actie")
    with transaction.atomic():
        publicatie = get_object_or_404(Publicatie.objects.select_for_update(), pk=pk)
        if publicatie.akkoord:
            # Een oud tabblad: wat akkoord is, verandert niet ongemerkt.
            messages.error(request, "Hier staat al akkoord op. Kies eerst Wijzigen.")
            return redirect(publicatie)
        oud = _inhoud(publicatie)
        publicatie.titel = request.POST.get("titel", "").strip()[:80]
        publicatie.tekst = request.POST.get("tekst", "").replace("\r\n", "\n").strip()[:2200]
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

        if actie == "reel":
            if not 0 < len(fotos) <= Publicatie.MAX_FOTOS_REEL:
                messages.error(request, f"Een reel kan met 1 tot {Publicatie.MAX_FOTOS_REEL} foto's.")
            elif publicatie.reel_nu != Publicatie.ReelStand.BEZIG:
                reel.start(publicatie)
        elif actie == "akkoord":
            if not fotos:
                messages.error(request, "Er staan geen foto's meer in. Kies eerst foto's.")
            elif publicatie.reel_nu == Publicatie.ReelStand.BEZIG:
                messages.error(request, "De reel wordt nog gemaakt. Bekijk hem eerst en geef dan akkoord.")
            else:
                publicatie.akkoord_op = timezone.now()
                publicatie.akkoord_door = request.user
                publicatie.save(update_fields=["akkoord_op", "akkoord_door"])
                messages.success(request, "Akkoord. Je kunt het nu delen.")
        else:
            messages.success(request, "Opgeslagen.")
    return redirect(publicatie)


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
    messages.success(request, "Verwijderd. De foto's staan nog gewoon bij de klus.")
    return redirect(klus)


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
        if publicatie.is_social and publicatie.tekst:
            pak.writestr("tekst.txt", publicatie.tekst)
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
