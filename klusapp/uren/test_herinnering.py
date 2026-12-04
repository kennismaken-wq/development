"""Pushmelding om 18:30 en 07:30 aan wie op een klus stond en geen uren
schreef (uren/herinnering.py, manage.py herinner_uren)."""
from datetime import date, time
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.test import TestCase, override_settings

from klussen.models import Klus
from medewerkers.models import Medewerker
from pushberichten.models import Abonnement

from . import herinnering
from .models import Aanwezigheid, Inzet, Uurblok

DONDERDAG = date(2026, 12, 3)


@override_settings(PUSHMELDINGEN=True)
@patch("pushberichten.versturen.stuur", return_value=True)
class HerinneringTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        werkdagen = [0, 1, 2, 3, 4]
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam", vaste_werkdagen=werkdagen)
        cls.lot = Medewerker.objects.create_user("lot", password="x", first_name="Lot", vaste_werkdagen=werkdagen)
        cls.klus = Klus.objects.create(naam="Tuin Vermeer")
        cls.haag = Klus.objects.create(naam="Haag Dijkweg")
        for wie in (cls.sam, cls.lot):
            Abonnement.objects.create(medewerker=wie, endpoint=f"https://push.example/{wie.username}", p256dh="p", auth="a")

    def draai(self, vandaag, *argumenten):
        uit = StringIO()
        with patch("uren.periode.vandaag", return_value=vandaag):
            call_command("herinner_uren", *argumenten, stdout=uit)
        return uit.getvalue()

    def ontvangers(self, stuur):
        return [aanroep.args[0].medewerker for aanroep in stuur.call_args_list]

    def test_avond_alleen_wie_ingepland_was_zonder_uren(self, stuur):
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=DONDERDAG)
        Inzet.objects.create(medewerker=self.lot, klus=self.klus, datum=DONDERDAG)
        Uurblok.objects.create(
            medewerker=self.lot, klus=self.klus, datum=DONDERDAG, begintijd=time(7), eindtijd=time(16)
        )
        uit = self.draai(DONDERDAG)
        self.assertEqual(self.ontvangers(stuur), [self.sam])
        _, titel, tekst, url = stuur.call_args.args
        self.assertEqual(titel, "Uren invullen")
        self.assertIn("vandaag op Tuin Vermeer", tekst)
        self.assertEqual(url, "/uren/?dag=2026-12-03")
        self.assertEqual(stuur.call_args.kwargs["tag"], "uren-2026-12-03")
        self.assertIn("1 zonder uren", uit)

    def test_ochtend_gaat_over_gisteren(self, stuur):
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=DONDERDAG)
        Inzet.objects.create(medewerker=self.sam, klus=self.haag, datum=DONDERDAG)
        self.draai(date(2026, 12, 4), "--gisteren")
        _, titel, tekst, url = stuur.call_args.args
        self.assertEqual(titel, "Uren van gisteren")
        self.assertIn("donderdag 3 december", tekst)
        self.assertIn("Tuin Vermeer en Haag Dijkweg", tekst)
        self.assertEqual(url, "/uren/?dag=2026-12-03")
        # Zelfde tag als de avondmelding: die wordt vervangen.
        self.assertEqual(stuur.call_args.kwargs["tag"], "uren-2026-12-03")

    def test_ochtend_niet_als_het_inmiddels_gebeurd_is(self, stuur):
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=DONDERDAG)
        Uurblok.objects.create(
            medewerker=self.sam, klus=self.klus, datum=DONDERDAG, begintijd=time(7), eindtijd=time(9)
        )
        self.draai(date(2026, 12, 4), "--gisteren")
        stuur.assert_not_called()

    def test_niet_ingepland_geen_melding(self, stuur):
        self.draai(DONDERDAG)
        stuur.assert_not_called()

    def test_niet_op_feestdag_of_buiten_dienst(self, stuur):
        kerst = date(2026, 12, 25)
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=kerst)
        self.draai(kerst)
        stuur.assert_not_called()

        Inzet.objects.create(medewerker=self.lot, klus=self.klus, datum=DONDERDAG)
        self.lot.uit_dienst_sinds = DONDERDAG
        self.lot.save()
        self.draai(DONDERDAG)
        stuur.assert_not_called()

    def test_afwezig_geen_melding(self, stuur):
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=DONDERDAG)
        # Afwezig zetten haalt de inzet weg (Aanwezigheid.save).
        Aanwezigheid.objects.create(medewerker=self.sam, datum=DONDERDAG, aanwezig=False, reden="ziek")
        self.assertEqual(herinnering.wie_vergat(DONDERDAG), [])
        self.draai(DONDERDAG)
        stuur.assert_not_called()

    @override_settings(PUSHMELDINGEN=False)
    def test_doet_niets_als_meldingen_uit_staan(self, stuur):
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=DONDERDAG)
        uit = self.draai(DONDERDAG)
        stuur.assert_not_called()
        self.assertIn("staan uit", uit)
