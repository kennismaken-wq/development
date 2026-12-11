"""Wie in het account van een medewerker mag kijken (Medewerker.mag_meekijken).

    manage.py meekijken                  # laat zien wie het mag
    manage.py meekijken maarten pieter   # deze twee mogen het
    manage.py meekijken pieter --uit     # pieter niet meer

Bewust niet in de app zelf: een eigenaar moet zichzelf dit recht niet kunnen
geven. Alleen een eigenaar kan het ook echt gebruiken (Medewerker.kan_meekijken).
"""

from django.core.management.base import BaseCommand, CommandError

from medewerkers.models import Medewerker


class Command(BaseCommand):
    help = "Zet het recht om mee te kijken in het account van een medewerker aan of uit."

    def add_arguments(self, parser):
        parser.add_argument("gebruikersnamen", nargs="*")
        parser.add_argument("--uit", action="store_true", help="Het recht weghalen in plaats van geven.")

    def handle(self, *args, gebruikersnamen, uit, **opties):
        for naam in gebruikersnamen:
            persoon = Medewerker.alle.filter(username__iexact=naam).first()
            if persoon is None:
                raise CommandError(f"Geen account '{naam}'.")
            persoon.mag_meekijken = not uit
            persoon.save(update_fields=["mag_meekijken"])
            if not uit and not persoon.is_eigenaar:
                self.stdout.write(f"Let op: {persoon.naam} is geen eigenaar en kan pas meekijken als hij dat wordt.")

        mogen = Medewerker.alle.filter(mag_meekijken=True).order_by("username")
        if mogen:
            self.stdout.write("Mogen meekijken: " + ", ".join(f"{m.naam} ({m.username})" for m in mogen))
        else:
            self.stdout.write("Niemand mag meekijken.")
