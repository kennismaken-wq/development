"""De rekensommen achter het scherm Cijfers (fase 2, statistieken).

Eén jaar tegelijk, voor de eigenaar: waar gaan de uren heen (per maand en
per soort werk), wie schreef ze, welke klussen kosten het meest, en waar
lopen de uren over de begroting. In Python en niet in SQL, om dezelfde
reden als uren/totalen.py: de duur van een uurblok staat nergens opgeslagen.
Een jaar is een paar duizend blokken; dat is in één query binnen.

Verborgen beheeraccounts tellen nergens mee.
"""
from datetime import date

from klussen.models import Klus
from medewerkers.models import Medewerker

from .kalender import als_uren
from .models import Uurblok

# Een mandag is acht uur: zo rekent Maarten een klus door.
MANDAG_MINUTEN = 8 * 60

SOORTEN = [Klus.Soort.AANLEG, Klus.Soort.ONDERHOUD, Klus.Soort.VAN_EE]
MAANDEN = ["jan", "feb", "mrt", "apr", "mei", "jun", "jul", "aug", "sep", "okt", "nov", "dec"]


def _minuten(begin, eind, pauze=0):
    """Gewerkte minuten van een blok: begin tot eind, min de pauze erin."""
    return (eind.hour * 60 + eind.minute) - (begin.hour * 60 + begin.minute) - pauze


def als_mandagen(minuten):
    """Mandagen op één decimaal, met een komma: 12,5."""
    return f"{minuten / MANDAG_MINUTEN:.1f}".replace(".", ",")


def _procent(deel, geheel):
    return round(100 * deel / geheel) if geheel else 0


def jaren_met_uren(vandaag):
    """Van het eerste jaar met uren tot en met dit jaar."""
    eerste = Uurblok.objects.filter(medewerker__verborgen=False).order_by("datum").values_list("datum", flat=True).first()
    return list(range(eerste.year if eerste else vandaag.year, vandaag.year + 1))


def jaaroverzicht(jaar, is_dit_jaar=True):
    """Alles wat het scherm toont voor één kalenderjaar."""
    blokken = Uurblok.objects.filter(datum__year=jaar, medewerker__verborgen=False).values_list(
        "medewerker_id", "klus_id", "datum", "begintijd", "eindtijd", "pauze_minuten"
    )
    per_maand = [dict.fromkeys(SOORTEN, 0) for _ in range(12)]
    per_mens, per_klus = {}, {}
    for medewerker_id, klus_id, datum, begin, eind, pauze in blokken:
        minuten = _minuten(begin, eind, pauze)
        mens = per_mens.setdefault(medewerker_id, {"minuten": 0, "dagen": set()})
        mens["minuten"] += minuten
        mens["dagen"].add(datum)
        per_klus[klus_id] = per_klus.get(klus_id, 0) + minuten

    klussen = Klus.objects.in_bulk(per_klus)
    for medewerker_id, klus_id, datum, begin, eind, pauze in blokken:
        soort = klussen[klus_id].soort
        if soort in per_maand[datum.month - 1]:
            per_maand[datum.month - 1][soort] += _minuten(begin, eind, pauze)

    totaal = sum(per_klus.values())
    drukste_maand = max((sum(m.values()) for m in per_maand), default=0)
    maanden = []
    for nummer, maand in enumerate(per_maand):
        som = sum(maand.values())
        maanden.append(
            {
                "naam": MAANDEN[nummer],
                # hele uren: "46,25" past op een telefoon niet boven de staaf
                "uren": str(round(som / 60)) if som else "",
                "minuten": som,
                # hoogte van de hele staaf, en per soort het aandeel erin
                "hoogte": _procent(som, drukste_maand),
                "delen": [{"soort": s, "aandeel": _procent(maand[s], som)} for s in SOORTEN if maand[s]],
            }
        )

    soorten = []
    for soort in SOORTEN:
        minuten = sum(m[soort] for m in per_maand)
        soorten.append(
            {"soort": soort, "label": Klus.Soort(soort).label, "minuten": minuten, "uren": als_uren(minuten),
             "procent": _procent(minuten, totaal)}
        )
    # Los afgerond kan het 101% worden (42 + 50 + 9). Het verschil gaat naar
    # de grootste, daar valt een procent het minst op.
    if totaal:
        max(soorten, key=lambda s: s["minuten"])["procent"] += 100 - sum(s["procent"] for s in soorten)

    mensen = []
    meeste = max((m["minuten"] for m in per_mens.values()), default=0)
    for medewerker in Medewerker.objects.filter(pk__in=per_mens):
        rij = per_mens[medewerker.pk]
        mensen.append(
            {
                "medewerker": medewerker,
                "minuten": rij["minuten"],
                "uren": als_uren(rij["minuten"]),
                "dagen": len(rij["dagen"]),
                "breedte": _procent(rij["minuten"], meeste),
            }
        )
    mensen.sort(key=lambda rij: (-rij["minuten"], rij["medewerker"].naam))

    meeste_klus = max(per_klus.values(), default=0)
    top = [
        {
            "klus": klussen[pk],
            "uren": als_uren(minuten),
            "mandagen": als_mandagen(minuten),
            "breedte": _procent(minuten, meeste_klus),
        }
        for pk, minuten in sorted(per_klus.items(), key=lambda paar: (-paar[1], klussen[paar[0]].naam.lower()))[:10]
    ]

    return {
        "jaar": jaar,
        "totaal_uren": als_uren(totaal),
        "mandagen": als_mandagen(totaal),
        "aantal_mensen": len(mensen),
        "aantal_klussen": len(per_klus),
        "maanden": maanden,
        "soorten": soorten,
        "mensen": mensen,
        "klussen": top,
        "begroting": begroting(jaar, per_klus, is_dit_jaar),
        "leeg": not totaal,
    }


def begroting(jaar, minuten_dit_jaar, is_dit_jaar=True):
    """Klussen met begrote uren, de grootste overschrijding bovenaan.

    Aanleg en Van Ee zijn projecten: daar tellen alle uren van de klus, ook
    die van vorig jaar. Onderhoud is per jaar begroot, dus daar tellen de
    uren van het gekozen jaar. Een klus zonder uren in het gekozen jaar staat
    er alleen als hij nog loopt én je naar het lopende jaar kijkt: in een
    jaar dat voorbij is, zegt "0 van 100" niets meer.
    """
    rijen = []
    kandidaten = Klus.objects.filter(begrote_uren__gt=0)
    projecten = [k.pk for k in kandidaten if k.soort != Klus.Soort.ONDERHOUD]
    alle_jaren = {}
    for klus_id, begin, eind, pauze in Uurblok.objects.filter(
        klus_id__in=projecten, medewerker__verborgen=False, datum__lte=date(jaar, 12, 31)
    ).values_list("klus_id", "begintijd", "eindtijd", "pauze_minuten"):
        alle_jaren[klus_id] = alle_jaren.get(klus_id, 0) + _minuten(begin, eind, pauze)

    for klus in kandidaten:
        dit_jaar = minuten_dit_jaar.get(klus.pk, 0)
        if not dit_jaar and not (klus.actief and is_dit_jaar):
            continue
        per_jaar = klus.soort == Klus.Soort.ONDERHOUD
        gewerkt = dit_jaar if per_jaar else alle_jaren.get(klus.pk, 0)
        procent = _procent(gewerkt, klus.begrote_uren * 60)
        rijen.append(
            {
                "klus": klus,
                "gewerkt": als_uren(gewerkt),
                "begroot": klus.begrote_uren,
                "per_jaar": per_jaar,
                "procent": procent,
                "breedte": min(procent, 100),
                "over": procent > 100,
                "verschil": als_uren(abs(gewerkt - klus.begrote_uren * 60)),
            }
        )
    rijen.sort(key=lambda rij: (-rij["procent"], rij["klus"].naam.lower()))
    return rijen
