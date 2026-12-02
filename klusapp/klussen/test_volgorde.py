"""Aanleg en Van Ee staan op hun begin in de werkplanning, niet op naam."""
from datetime import date

from django.test import TestCase
from django.urls import reverse

from medewerkers.models import Medewerker
from uren.models import Inzet, Klusdag

from .models import Klus


class VolgordeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="test1234", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.sam = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )

    def setUp(self):
        self.client.force_login(self.maarten)

    def klus(self, naam, start, **velden):
        return Klus.objects.create(naam=naam, startdatum=start, **velden)

    def namen(self, **filters):
        antwoord = self.client.get(reverse("klussen"), filters)
        return [k.naam for k in antwoord.context["klussen"]]

    def test_aanleg_op_startdatum_niet_op_naam(self):
        self.klus("Aaltjesweg", date(2026, 6, 1))
        self.klus("Zandpad", date(2026, 3, 1))
        self.klus("Middenlaan", date(2026, 4, 1))
        self.assertEqual(self.namen(), ["Zandpad", "Middenlaan", "Aaltjesweg"])

    def test_eerste_dag_op_de_werkplanning_gaat_voor_de_startdatum(self):
        vroeg = self.klus("Vroeg op papier", date(2026, 3, 1))
        laat = self.klus("Laat op papier", date(2026, 5, 1))
        self.klus("Ertussen", date(2026, 3, 15))
        # Uitgesteld naar april; de ander staat al in februari op iemand.
        Klusdag.objects.create(klus=vroeg, datum=date(2026, 4, 10))
        Klusdag.objects.create(klus=vroeg, datum=date(2026, 4, 11))
        Inzet.objects.create(klus=laat, medewerker=self.sam, datum=date(2026, 2, 20))
        self.assertEqual(self.namen(), ["Laat op papier", "Ertussen", "Vroeg op papier"])

    def test_gelijke_dag_op_naam_en_zonder_begin_achteraan(self):
        self.klus("Zonder begin", None)
        self.klus("Berkenlaan", date(2026, 3, 1))
        self.klus("Akkerweg", date(2026, 3, 1))
        self.assertEqual(self.namen(), ["Akkerweg", "Berkenlaan", "Zonder begin"])

    def test_van_ee_ook_op_begin(self):
        self.klus("Kristal", date(2026, 9, 1), soort=Klus.Soort.VAN_EE)
        self.klus("Pinasplein", date(2026, 2, 1), soort=Klus.Soort.VAN_EE)
        self.assertEqual(self.namen(soort="van_ee"), ["Pinasplein", "Kristal"])

    def test_afgerond_nieuwste_bovenaan(self):
        self.klus("Oud", date(2025, 3, 1), actief=False)
        self.klus("Nieuw", date(2026, 3, 1), actief=False)
        self.assertEqual(self.namen(scope="afgerond"), ["Nieuw", "Oud"])

    def test_onderhoud_blijft_op_naam(self):
        self.klus("Zwaluwhof", None, soort=Klus.Soort.ONDERHOUD)
        self.klus("Akkerweg", None, soort=Klus.Soort.ONDERHOUD)
        self.assertEqual(self.namen(soort="onderhoud"), ["Akkerweg", "Zwaluwhof"])

    def test_werkplanning_per_groep_op_begin(self):
        self.klus("Zandpad", date(2026, 3, 1))
        self.klus("Aaltjesweg", date(2026, 6, 1))
        self.klus("Pinasplein", date(2026, 2, 1), soort=Klus.Soort.VAN_EE)
        self.klus("Kristal", date(2026, 1, 5), soort=Klus.Soort.VAN_EE)
        self.klus("Zwaluwhof", None, soort=Klus.Soort.ONDERHOUD)
        self.klus("Akkerweg", None, soort=Klus.Soort.ONDERHOUD)
        antwoord = self.client.get(reverse("aanwezigheid"), {"dag": "2026-03-02"})
        self.assertEqual(
            [rij["klus"].naam for rij in antwoord.context["klusrijen"]],
            ["Zandpad", "Aaltjesweg", "Kristal", "Pinasplein", "Akkerweg", "Zwaluwhof"],
        )

    def test_veel_planning_vermenigvuldigt_de_query_niet(self):
        from . import volgorde

        klus = self.klus("Groot", date(2026, 3, 1))
        for dag in range(1, 21):
            Klusdag.objects.create(klus=klus, datum=date(2026, 4, dag))
            Inzet.objects.create(klus=klus, medewerker=self.sam, datum=date(2026, 5, dag))
        sql = str(volgorde.met_begin(Klus.objects.all()).query)
        self.assertNotIn("JOIN", sql)
        self.assertEqual(volgorde.begin_van(volgorde.met_begin(Klus.objects.all()).get()), date(2026, 4, 1))
