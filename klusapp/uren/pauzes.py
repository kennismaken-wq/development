"""Pauzes: de standaardpauzes van een werkdag en wat ze van de uren afhalen.

Maartens idee (wijzigingenlijst De Groene M, dec. 2026): na het invullen van
de uren staan er twee pauzes in de agenda, 10:00–10:30 en 13:00–13:30, die je
kunt verschuiven als je de pauze op een ander moment hield. Wat een pauze met
een uurblok overlapt, gaat van dat blok af.

De aftrek staat opgeslagen op het blok (Uurblok.pauze_minuten), zodat alle
bestaande sommen — export, weekoverzicht, Cijfers, het startscherm — de
gewerkte tijd kennen zonder de pauzes zelf te hoeven ophalen.
"""
from datetime import time

from django.db import transaction

STANDAARD = [(time(10, 0), time(10, 30)), (time(13, 0), time(13, 30))]


def _min(tijd):
    return tijd.hour * 60 + tijd.minute


def _samengevoegd(pauzes):
    """Pauzes als (begin, eind) in minuten, overlappende samengevoegd, zodat
    twee pauzes over elkaar niet dubbel aftrekken."""
    vakken = sorted((_min(p.begintijd), _min(p.eindtijd)) for p in pauzes)
    uit = []
    for begin, eind in vakken:
        if uit and begin <= uit[-1][1]:
            uit[-1] = (uit[-1][0], max(uit[-1][1], eind))
        else:
            uit.append((begin, eind))
    return uit


def aftrek(begintijd, eindtijd, vakken):
    """Minuten pauze binnen één blok, met vakken uit _samengevoegd."""
    begin, eind = _min(begintijd), _min(eindtijd)
    return sum(max(0, min(eind, p_eind) - max(begin, p_begin)) for p_begin, p_eind in vakken)


def herbereken(medewerker_id, datum):
    """Zet pauze_minuten opnieuw op elk uurblok van deze medewerker op deze
    dag. Met update() en niet save(): Uurblok.save roept deze functie zelf
    aan."""
    from .models import Pauze, Uurblok

    vakken = _samengevoegd(Pauze.objects.filter(medewerker_id=medewerker_id, datum=datum))
    for pk, begin, eind, huidig in Uurblok.objects.filter(medewerker_id=medewerker_id, datum=datum).values_list(
        "pk", "begintijd", "eindtijd", "pauze_minuten"
    ):
        nieuw = aftrek(begin, eind, vakken)
        if nieuw != huidig:
            Uurblok.objects.filter(pk=pk).update(pauze_minuten=nieuw)


def na_verwijderen(medewerker_id, datum):
    """Het laatste blok van een dag weg: dan ook de pauzes van die dag, anders
    blijven ze los in de agenda staan en komen ze bij nieuwe uren niet meer
    vanzelf terug. Anders alleen opnieuw verdelen."""
    from .models import Pauze, Uurblok

    if not Uurblok.objects.filter(medewerker_id=medewerker_id, datum=datum).exists():
        Pauze.objects.filter(medewerker_id=medewerker_id, datum=datum).delete()
    else:
        herbereken(medewerker_id, datum)


def standaard_bij_eerste_blok(medewerker_id, datum):
    """Bij het eerste uurblok van een dag de twee standaardpauzes erbij. Niet
    als er die dag al pauzes staan, en niet bij een tweede blok: wie een pauze
    heeft weggehaald, krijgt hem bij het volgende blok niet terug. Geeft True
    als ze erbij zijn gezet."""
    from .models import Pauze, Uurblok

    with transaction.atomic():
        if Uurblok.objects.filter(medewerker_id=medewerker_id, datum=datum).count() != 1:
            return False
        if Pauze.objects.filter(medewerker_id=medewerker_id, datum=datum).exists():
            return False
        Pauze.objects.bulk_create(
            Pauze(medewerker_id=medewerker_id, datum=datum, begintijd=begin, eindtijd=eind)
            for begin, eind in STANDAARD
        )
        herbereken(medewerker_id, datum)
    return True


def tekenen(pauzes, blokken):
    """Pauzes van één dag als iets wat de agenda direct kan tekenen, met
    dezelfde maten als kalender.plaats_blokken. Een pauze die nergens over
    een uurblok valt, krijgt `telt` False: die staat er lichter."""
    from . import kalender

    getekend = []
    for pauze in pauzes:
        vak = [(_min(pauze.begintijd), _min(pauze.eindtijd))]
        telt = any(aftrek(b.begintijd, b.eindtijd, vak) for b in blokken)
        begin = max(_min(pauze.begintijd), kalender.START_MIN)
        eind = min(_min(pauze.eindtijd), kalender.EIND_MIN)
        if eind <= begin:
            continue
        getekend.append(
            {
                "pauze": pauze,
                "telt": telt,
                "top": round((begin - kalender.START_MIN) / kalender.VAK_MIN * kalender.RIJ_H),
                "hoogte": round(max((eind - begin) / kalender.VAK_MIN * kalender.RIJ_H - 2, 14)),
            }
        )
    return getekend
