"""Pushmelding aan wie op een klus stond en geen uren schreef.

Twee timers op de server (docs/DEPLOY.md):

    18:30  manage.py herinner_uren             over vandaag
    07:30  manage.py herinner_uren --gisteren  over gisteren, als het dan nog
                                               niet gebeurd is

Wat er precies telt staat in uren/herinnering.py. Doet niets als
pushmeldingen uit staan (settings.PUSHMELDINGEN).
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand

from uren import herinnering, periode


class Command(BaseCommand):
    help = "Stuur een pushmelding aan wie op een klus stond en nog geen uren schreef."

    def add_arguments(self, parser):
        parser.add_argument(
            "--gisteren", action="store_true", help="Over gisteren (de ochtendmelding) in plaats van vandaag."
        )

    def handle(self, *args, gisteren=False, **opties):
        if not settings.PUSHMELDINGEN:
            self.stdout.write("Pushmeldingen staan uit (KLUSAPP_PUSHMELDINGEN); niets verstuurd.")
            return
        dag = periode.vandaag() - timedelta(days=1) if gisteren else periode.vandaag()
        mensen, toestellen = herinnering.stuur_herinneringen(dag, ochtend=gisteren)
        self.stdout.write(f"{dag:%d-%m-%Y}: {mensen} zonder uren, melding naar {toestellen} toestel(len).")
