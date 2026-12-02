"""De volgorde van klussen in lijsten: op het begin in de werkplanning.

Aanleg en Van Ee zijn projecten met een begin; Maarten wil ze zien in de
volgorde waarin ze van start gaan, niet op naam (wijzigingenlijst De Groene
M, dec. 2026). "Begin" is de eerste dag waarop de klus op de werkplanning
staat (een klusdag, of iemand die erop is ingepland). Staat hij daar nog
niet, dan telt de startdatum van de klus zelf. Onderhoud heeft geen begin
en blijft op naam.
"""
from datetime import date

from django.db.models import OuterRef, Subquery

from .models import Klus

MET_BEGIN = (Klus.Soort.AANLEG, Klus.Soort.VAN_EE)


def met_begin(klussen):
    """Zet op elke klus uit de queryset `eerste_klusdag` en `eerste_inzet`,
    waar begin_van() mee rekent. Twee losse subqueries: klusdagen en inzet
    in één query joinen gaf per klus klusdagen × inzet rijen (91.000 bij een
    jaar proefdata, stresstest 02-12-2026) en dat groeit elk jaar door."""
    from uren.models import Inzet, Klusdag

    def eerste(model):
        return Subquery(model.objects.filter(klus=OuterRef("pk")).order_by("datum").values("datum")[:1])

    return klussen.annotate(eerste_klusdag=eerste(Klusdag), eerste_inzet=eerste(Inzet))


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
