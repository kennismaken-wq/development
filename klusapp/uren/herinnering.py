"""Herinnering op de telefoon als je op een klus stond en geen uren schreef.

Twee momenten (Thijmen, 04-12-2026): om 18:30 dezelfde dag, en om 07:30 de
volgende ochtend nog een keer als het dan nog niet gebeurd is. Draait via
`manage.py herinner_uren` op twee timers op de server (docs/DEPLOY.md).

Wie telt: wie die dag op de werkplanning op een klus stond (Inzet) en die dag
geen enkel uurblok heeft. Dezelfde vraag als "ingepland, geen uren" op het
weekoverzicht, maar dan voor één dag en ook voor vandaag. Op een vrije
feestdag, een afwezige dag of buiten dienst staat niemand op een klus (zie
bezetting.rooster), dus dan komt er ook geen melding.

De melding gaat alleen naar toestellen waar meldingen aanstaan
(pushberichten.Abonnement). Beide meldingen hebben dezelfde tag: die van de
ochtend vervangt die van de avond op de telefoon, in plaats van er twee te
laten staan.
"""
from django.urls import reverse
from django.utils import formats, translation

from medewerkers.models import Medewerker

from . import bezetting
from .models import Inzet, Uurblok


def wie_vergat(dag):
    """[(medewerker, [klusnamen])] — op een klus ingepland op `dag`, zonder
    uren op die dag."""
    met_inzet = set(Inzet.objects.filter(datum=dag).values_list("medewerker_id", flat=True))
    met_uren = set(Uurblok.objects.filter(datum=dag).values_list("medewerker_id", flat=True))
    kandidaten = list(Medewerker.objects.filter(pk__in=met_inzet - met_uren).order_by("first_name", "username"))
    cellen = bezetting.rooster(kandidaten, [dag])
    uitkomst = []
    for medewerker in kandidaten:
        cel = cellen[(medewerker.pk, dag)]
        if cel.klussen:
            uitkomst.append((medewerker, [klus.naam for klus in cel.klussen]))
    return uitkomst


def _opsomming(namen):
    if len(namen) == 1:
        return namen[0]
    return ", ".join(namen[:-1]) + " en " + namen[-1]


def bericht(dag, klusnamen, ochtend):
    """(titel, tekst) van de melding."""
    klussen = _opsomming(klusnamen)
    if not ochtend:
        return "Uren invullen", f"Je stond vandaag op {klussen}. Vul je uren even in, nu je het nog weet."
    with translation.override("nl"):
        wanneer = formats.date_format(dag, "l j F")
    return (
        "Uren van gisteren",
        f"Je stond gisteren ({wanneer}) op {klussen}, maar je uren staan er nog niet in.",
    )


def stuur_herinneringen(dag, ochtend):
    """Stuur de meldingen voor `dag`. Geeft (aantal mensen, aantal toestellen
    waar een melding heen ging)."""
    from pushberichten import versturen
    from pushberichten.models import Abonnement

    mensen = wie_vergat(dag)
    toestellen = 0
    url = f"{reverse('mijn_uren')}?dag={dag.isoformat()}"
    for medewerker, klusnamen in mensen:
        titel, tekst = bericht(dag, klusnamen, ochtend)
        for abonnement in Abonnement.objects.filter(medewerker=medewerker):
            # Twaalf uur bewaren als de telefoon uit staat: de avondmelding
            # mag 's nachts nog binnenkomen, daarna komt die van de ochtend.
            toestellen += bool(
                versturen.stuur(abonnement, titel, tekst, url, tag=f"uren-{dag.isoformat()}", ttl=12 * 3600)
            )
    return len(mensen), toestellen
