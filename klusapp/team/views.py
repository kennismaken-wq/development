"""Ons team: iedereen die bij De Groene M werkt of werkte, met per persoon
zijn foto's, zijn klussen, zijn uren en zijn beste score in het springspel.

Geen eigen model: alles komt uit wat er al is (Uurblok, Bijlage, BesteScore).
Collega's zien elkaars mobiele nummer, verjaardag (zonder jaar) en datum in
dienst. Adres en noodcontact staan hier bewust niet; die zijn voor de
eigenaar en staan op de persoonskaart bij Medewerkers.
"""

from datetime import date

from django.contrib.auth.decorators import login_required
from django.db.models import Min, Sum
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from django.utils import timezone

from klussen.models import Bijlage
from klussen.views import _fotos_tot
from medewerkers.models import Medewerker
from medewerkers.rechten import alleen_eigenaar
from spel.models import BesteScore
from spel.scorebord import ranglijst
from uren import bezetting
from uren.kalender import als_uren
from uren.models import Aanwezigheid, Inzet, Uurblok
from uren.totalen import DUUR_IN_MINUTEN


@login_required
def team(request):
    """Een fotowand in drie groepen (Maarten, 09-12-2026): het vaste team
    bovenaan, daaronder de instappers (oproep-, seizoens- en nulurenkrachten)
    en onderaan de Legends, iedereen die er gewerkt heeft. Tik op een foto en
    je komt op het informatiescherm met de foto's van die persoon.

    Een instapper herkennen we aan een lege lijst vaste werkdagen: zo staat
    een oproepkracht ook al in het model (Medewerker.vaste_werkdagen), en zo
    zet de eigenaar hem bij Medewerkers. Geen apart vinkje dat uit de pas kan
    lopen met de werkplanning."""
    # Uit dienst zetten maakt een account ook inactief (medewerker_dienst);
    # die mensen horen hier juist wel, als Legend.
    mensen = list(Medewerker.objects.select_related("beste_score"))
    in_dienst = [m for m in mensen if m.is_active and not m.uit_dienst_sinds]
    # Sinds 16-12-2026 is dit ook het scherm Medewerkers: de eigenaar ziet
    # onder elke foto hoeveel ingeplande dagen deze maand al uren hebben.
    if request.user.is_eigenaar:
        vandaag = timezone.localdate()
        dekking = bezetting.urendekking(in_dienst, vandaag, vanaf=vandaag.replace(day=1))
        for m in in_dienst:
            m.dekking = dekking[m.pk]
    return render(
        request,
        "team/lijst.html",
        {
            "vast": [m for m in in_dienst if m.vaste_werkdagen],
            "instappers": [m for m in in_dienst if not m.vaste_werkdagen],
            # Ook een account dat op inactief staat zonder datum (kan via
            # /beheer/): anders stond hij in geen van de lijsten.
            "legends": sorted(
                (m for m in mensen if m.uit_dienst_sinds or not m.is_active),
                key=lambda m: m.uit_dienst_sinds or date.min,
                reverse=True,
            ),
        },
    )


def _klussen_van(persoon):
    """Op welke klussen iemand gewerkt heeft, de laatste eerst, met per klus
    zijn uren en de periode. Afgeleid uit de geschreven uren, net als het
    tabblad Uren in het klusdossier (uren/totalen.py)."""
    verzameld = {}
    for blok in Uurblok.objects.filter(medewerker=persoon).select_related("klus").only(
        "datum", "begintijd", "eindtijd", "pauze_minuten", "klus"
    ):
        rij = verzameld.setdefault(blok.klus_id, {"klus": blok.klus, "minuten": 0, "dagen": set()})
        rij["minuten"] += blok.duur_minuten
        rij["dagen"].add(blok.datum)
    rijen = [
        {
            "klus": rij["klus"],
            "uren": als_uren(rij["minuten"]),
            "aantal_dagen": len(rij["dagen"]),
            "eerste_dag": min(rij["dagen"]),
            "laatste_dag": max(rij["dagen"]),
        }
        for rij in verzameld.values()
    ]
    rijen.sort(key=lambda rij: (rij["laatste_dag"], rij["klus"].naam), reverse=True)
    return rijen


@login_required
def persoon(request, pk):
    persoon = get_object_or_404(Medewerker.objects, pk=pk)

    # Uren van een ander zijn voor de eigenaar: een medewerker ziet alleen
    # zijn eigen uren, ook in het klusdossier (SPEC §2). Dus het totaal en de
    # uren per klus alleen voor de eigenaar en voor jezelf; dat geldt ook voor
    # het aantal dagen en de periode per klus. Collega's zien alleen op welke
    # klussen iemand werkte (zo gevraagd door Thijmen, 17-11-2026).
    mag_uren_zien = request.user.is_eigenaar or request.user.pk == persoon.pk

    # "Uur gewerkt" telt alles wat er in de app staat, dus vanaf de eerste
    # dag dat iemand uren schreef: oudere uren (uit de Excel) zitten er niet in.
    uren = Uurblok.objects.filter(medewerker=persoon).aggregate(minuten=Sum(DUUR_IN_MINUTEN), eerste=Min("datum"))
    totaal_minuten = uren["minuten"] or 0

    beste = BesteScore.objects.filter(medewerker=persoon).first()
    plaats = None
    if beste:
        for nummer, medewerker_id in enumerate(ranglijst().values_list("medewerker_id", flat=True), start=1):
            if medewerker_id == persoon.pk:
                plaats = nummer
                break

    fotos = (
        Bijlage.objects.zichtbaar_voor(request.user)
        .filter(toegevoegd_door=persoon, soort=Bijlage.Soort.FOTO)
        .select_related("toegevoegd_door", "klus")
        .order_by("-datum", "-toegevoegd_op")
    )
    raster_fotos, meer_url = _fotos_tot(request, fotos)

    # Voor de eigenaar: welke dagen deze maand nog uren missen, en welke van
    # eerder nog openstaan (uren/bezetting.urendekking).
    dekking = eerder = None
    meekijkbaar = False
    if request.user.is_eigenaar and persoon.is_active and not persoon.uit_dienst_sinds:
        from medewerkers.views import _wisselbaar

        vandaag = timezone.localdate()
        dekking = bezetting.urendekking([persoon], vandaag, vanaf=vandaag.replace(day=1))[persoon.pk]
        alles = bezetting.urendekking([persoon], vandaag)[persoon.pk]
        eerder = [paar for paar in alles["missend"] if paar not in dekking["missend"]]
        meekijkbaar = request.user.kan_meekijken and _wisselbaar().filter(pk=persoon.pk).exists()

    return render(
        request,
        "team/persoon.html",
        {
            "persoon": persoon,
            "is_ik": request.user.pk == persoon.pk,
            "mag_uren_zien": mag_uren_zien,
            "totaal_uren": als_uren(totaal_minuten),
            "uren_sinds": uren["eerste"],
            "klussen": _klussen_van(persoon),
            "beste": beste,
            "plaats": plaats,
            "raster_fotos": raster_fotos,
            "meer_url": meer_url,
            "aantal_fotos": fotos.count(),
            "terug": request.get_full_path(),
            "dekking": dekking,
            "eerder": eerder,
            "meekijkbaar": meekijkbaar,
        },
    )


@alleen_eigenaar
@require_POST
def geen_uren_nodig(request, pk):
    """Een dag uit "Ontbreekt nog" die geen uren hoeft (Thijmen, 16-12-2026).
    Geen vinkje "negeren": de werkplanning wordt rechtgezet, zodat
    Aanwezigheid, de cijfers en de urenherinnering hetzelfde zeggen.

    - afwezig: hij was er niet (ziek, vakantie, vrij, anders). Afwezig haalt
      hem die dag ook van zijn klussen af (Aanwezigheid.save).
    - niet_ingezet: hij was er wel, maar niet op die klus. Alleen de inzet
      van die dag gaat weg; aanwezig blijft hij volgens rooster.

    Alleen voor dagen voor vandaag, en alleen voor wie toen in dienst was:
    dezelfde dagen die in de lijst kunnen staan."""
    persoon = get_object_or_404(Medewerker.objects, pk=pk)
    terug = redirect("team_persoon", pk=persoon.pk)
    try:
        dag = date.fromisoformat(request.POST.get("datum", ""))
    except ValueError:
        return terug
    if dag >= timezone.localdate() or not bezetting.in_dienst_op(persoon, dag):
        return terug

    keuze = request.POST.get("keuze", "")
    wanneer = f"{dag:%d-%m}"
    if keuze.startswith("afwezig:"):
        reden = keuze.partition(":")[2]
        if reden not in Aanwezigheid.Reden.values:
            return terug
        Aanwezigheid.objects.update_or_create(
            medewerker=persoon, datum=dag, defaults={"aanwezig": False, "reden": reden, "opmerking": ""}
        )
        label = Aanwezigheid.Reden(reden).label.lower()
        messages.success(request, f"{persoon.naam} staat op {wanneer} als afwezig ({label}). De dag is uit de lijst.")
    elif keuze == "niet_ingezet":
        Inzet.objects.filter(medewerker=persoon, datum=dag).delete()
        messages.success(request, f"{persoon.naam} is op {wanneer} uit de planning gehaald. De dag is uit de lijst.")
    return terug
