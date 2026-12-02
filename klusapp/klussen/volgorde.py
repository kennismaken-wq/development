"""De volgorde van klussen in lijsten: op het begin in de werkplanning.

Aanleg en Van Ee zijn projecten met een begin; Maarten wil ze zien in de
volgorde waarin ze van start gaan, niet op naam (wijzigingenlijst De Groene
M, dec. 2026). "Begin" is de eerste dag waarop de klus op de werkplanning
staat (een klusdag, of iemand die erop is ingepland). Staat hij daar nog
niet, dan telt de startdatum van de klus zelf. Onderhoud heeft geen begin
en blijft op naam.
"""
from datetime import date

from django.db.models import Min

from .models import Klus

MET_BEGIN = (Klus.Soort.AANLEG, Klus.Soort.VAN_EE)


def met_begin(klussen):
    """Zet op elke klus uit de queryset `eerste_klusdag` en `eerste_inzet`,
    waar begin_van() mee rekent. Twee joins in één query vermenigvuldigen de
    rijen, maar een minimum heeft daar geen last van."""
    return klussen.annotate(eerste_klusdag=Min("klusdagen__datum"), eerste_inzet=Min("inzet__datum"))


def begin_van(klus):
    """De dag waarop de klus begint, of None als niemand dat weet."""
    gepland = [d for d in (klus.eerste_klusdag, klus.eerste_inzet) if d]
    return min(gepland) if gepland else klus.startdatum


def op_begin(klussen, nieuwste_eerst=False):
    """Sorteer een lijst klussen (uit met_begin) op hun begin. Zonder begin
    achteraan, en bij gelijke dag op naam."""
    def sleutel(klus):
        begin = begin_van(klus)
        if begin is None:
            return (1, 0, klus.naam.lower())
        dagen = (begin - date.min).days
        return (0, -dagen if nieuwste_eerst else dagen, klus.naam.lower())

    return sorted(klussen, key=sleutel)
