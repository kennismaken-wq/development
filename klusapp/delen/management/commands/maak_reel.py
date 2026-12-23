from django.core.management.base import BaseCommand

from delen import reel


class Command(BaseCommand):
    help = "Maakt de reel van een publicatie. Wordt door de app zelf gestart (delen/reel.py)."

    def add_arguments(self, parser):
        parser.add_argument("pk", type=int)
        parser.add_argument("opdracht")

    def handle(self, *args, pk, opdracht, **opties):
        reel.maak(pk, opdracht)
