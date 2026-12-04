"""Lijst Medewerkers: dagen ingepland, dagen gelogd en welke ingeplande dagen
nog uren missen (uren/bezetting.urendekking)."""
from datetime import date, time
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from klussen.models import Klus
from uren.bezetting import urendekking
from uren.models import Inzet, Uurblok

from .models import Medewerker

VANDAAG = date(2026, 12, 4)


class UrendekkingTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        cls.klus = Klus.objects.create(naam="Tuin Vermeer")
        cls.haag = Klus.objects.create(naam="Haag Dijkweg")

    def plan(self, dag, klus=None, wie=None):
        Inzet.objects.create(medewerker=wie or self.sam, klus=klus or self.klus, datum=dag)

    def uren(self, dag, wie=None):
        Uurblok.objects.create(
            medewerker=wie or self.sam, klus=self.klus, datum=dag, begintijd=time(7), eindtijd=time(15)
        )

    def dekking(self):
        return urendekking([self.sam], VANDAAG)[self.sam.pk]

    def test_telt_en_somt_missende_dagen_op(self):
        self.uren(date(2026, 11, 30))  # eerste uren in de app
        for dag in (date(2026, 12, 1), date(2026, 12, 2), date(2026, 12, 3)):
            self.plan(dag)
        self.plan(date(2026, 12, 3), klus=self.haag)
        self.uren(date(2026, 12, 2))
        d = self.dekking()
        self.assertEqual((d["ingepland"], d["gelogd"]), (3, 2))
        self.assertEqual(
            d["missend"],
            [(date(2026, 12, 3), ["Tuin Vermeer", "Haag Dijkweg"]), (date(2026, 12, 1), ["Tuin Vermeer"])],
        )

    def test_vandaag_planning_van_voor_de_app_en_feestdag_tellen_niet(self):
        self.plan(date(2026, 9, 1))  # Excel-tijd, voor de eerste uren
        self.uren(date(2026, 10, 1))
        self.plan(VANDAAG)  # vandaag is nog niet gemist
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=date(2026, 12, 25))
        d = self.dekking()
        self.assertEqual(d["sinds"], date(2026, 10, 1))
        self.assertEqual((d["ingepland"], d["missend"]), (0, []))

    def test_pas_vanaf_in_dienst(self):
        self.uren(date(2026, 10, 1), wie=self.maarten)
        self.sam.in_dienst_sinds = date(2026, 11, 1)
        self.sam.save()
        self.plan(date(2026, 10, 15))
        self.plan(date(2026, 11, 3))
        d = self.dekking()
        self.assertEqual(d["sinds"], date(2026, 11, 1))
        self.assertEqual(d["missend"], [(date(2026, 11, 3), ["Tuin Vermeer"])])

    def test_lijst_toont_het(self):
        self.uren(date(2026, 11, 30))
        self.plan(date(2026, 12, 1))
        self.client.force_login(self.maarten)
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            antwoord = self.client.get(reverse("medewerkers"))
        self.assertContains(antwoord, "<strong>1</strong> dag ingepland", html=False)
        self.assertContains(antwoord, "1 zonder uren")
        self.assertContains(antwoord, "di 1 dec 2026")
