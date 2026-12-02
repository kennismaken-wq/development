"""Het scherm Cijfers: statistieken per jaar voor de eigenaar."""
from datetime import date, time

from django.test import TestCase
from django.urls import reverse

from klussen.models import Klus
from medewerkers.models import Medewerker

from .models import Uurblok


class CijfersTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="test1234", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.sam = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )
        cls.tuin = Klus.objects.create(naam="Tuin Vermeer", soort=Klus.Soort.AANLEG, begrote_uren=10)
        cls.park = Klus.objects.create(naam="Parkzicht", soort=Klus.Soort.ONDERHOUD, begrote_uren=20)

    def setUp(self):
        self.client.force_login(self.maarten)

    def blok(self, wie, klus, dag, van=8, tot=16):
        return Uurblok.objects.create(medewerker=wie, klus=klus, datum=dag, begintijd=time(van), eindtijd=time(tot))

    def cijfers(self, jaar=2026):
        return self.client.get(reverse("cijfers"), {"jaar": jaar}).context

    def test_alleen_de_eigenaar(self):
        self.client.force_login(self.sam)
        self.assertEqual(self.client.get(reverse("cijfers")).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("cijfers")).status_code, 302)

    def test_leeg_jaar(self):
        antwoord = self.client.get(reverse("cijfers"))
        self.assertEqual(antwoord.status_code, 200)
        self.assertTrue(antwoord.context["leeg"])

    def test_totalen_maanden_en_soorten(self):
        self.blok(self.sam, self.tuin, date(2026, 3, 2))            # 8 uur aanleg, maart
        self.blok(self.maarten, self.tuin, date(2026, 3, 2), 8, 12)  # 4 uur aanleg, maart
        self.blok(self.sam, self.park, date(2026, 5, 4), 8, 12)      # 4 uur onderhoud, mei
        self.blok(self.sam, self.tuin, date(2025, 12, 1))            # vorig jaar
        c = self.cijfers()
        self.assertEqual(c["totaal_uren"], "16")
        self.assertEqual(c["mandagen"], "2,0")
        self.assertEqual((c["aantal_mensen"], c["aantal_klussen"]), (2, 2))
        self.assertEqual([m["minuten"] for m in c["maanden"]], [0, 0, 720, 0, 240] + [0] * 7)
        self.assertEqual(c["maanden"][2]["hoogte"], 100)
        self.assertEqual({s["soort"]: s["procent"] for s in c["soorten"]}, {"aanleg": 75, "onderhoud": 25, "van_ee": 0})
        self.assertEqual([(r["medewerker"], r["uren"], r["dagen"]) for r in c["mensen"]], [(self.sam, "12", 2), (self.maarten, "4", 1)])
        self.assertEqual([(r["klus"], r["mandagen"]) for r in c["klussen"]], [(self.tuin, "1,5"), (self.park, "0,5")])
        # bladeren naar het jaar ervoor, niet naar een jaar zonder uren
        self.assertEqual(c["vorig_jaar"], 2025)
        self.assertEqual(self.cijfers(2025)["totaal_uren"], "8")
        self.assertEqual(self.cijfers(1999)["jaar"], date.today().year)

    def test_begroting_project_telt_alle_jaren_onderhoud_alleen_dit_jaar(self):
        self.blok(self.sam, self.tuin, date(2025, 12, 1))        # 8 uur vorig jaar
        self.blok(self.sam, self.tuin, date(2026, 1, 5), 8, 12)  # 4 uur dit jaar: samen 12 van 10
        self.blok(self.sam, self.park, date(2025, 6, 1))         # telt niet mee voor 2026
        self.blok(self.sam, self.park, date(2026, 6, 1), 8, 13)  # 5 van 20
        rijen = {r["klus"]: r for r in self.cijfers()["begroting"]}
        self.assertEqual((rijen[self.tuin]["gewerkt"], rijen[self.tuin]["procent"], rijen[self.tuin]["over"]), ("12", 120, True))
        self.assertEqual(rijen[self.tuin]["verschil"], "2")
        self.assertEqual((rijen[self.park]["gewerkt"], rijen[self.park]["procent"], rijen[self.park]["over"]), ("5", 25, False))
        # de grootste overschrijding staat bovenaan
        self.assertEqual(self.cijfers()["begroting"][0]["klus"], self.tuin)
        html = self.client.get(reverse("cijfers"), {"jaar": 2026}).content.decode()
        self.assertIn("2 uur over de begroting (120%)", html)

    def test_verborgen_account_telt_niet_mee(self):
        beheer = Medewerker.alle.create_user("handigerai", password="x", rol=Medewerker.Rol.EIGENAAR)
        Medewerker.alle.filter(pk=beheer.pk).update(verborgen=True)
        self.blok(beheer, self.tuin, date(2026, 3, 2))
        self.blok(self.sam, self.tuin, date(2026, 3, 3), 8, 10)
        c = self.cijfers()
        self.assertEqual(c["totaal_uren"], "2")
        self.assertEqual([r["medewerker"] for r in c["mensen"]], [self.sam])

    def test_tegel_op_het_startscherm_van_de_eigenaar(self):
        self.assertIn(f'href="{reverse("cijfers")}"', self.client.get(reverse("start")).content.decode())
        self.client.force_login(self.sam)
        self.assertNotIn(f'href="{reverse("cijfers")}"', self.client.get(reverse("start")).content.decode())

    def test_onleesbaar_jaar_geeft_geen_fout(self):
        # "²" is voor isdigit() een cijfer, maar int() kan er niets mee.
        for jaar in ("²", "-1", "2026.5", "9" * 30, "abc"):
            antwoord = self.client.get(reverse("cijfers"), {"jaar": jaar})
            self.assertEqual(antwoord.status_code, 200, jaar)
            self.assertEqual(antwoord.context["jaar"], date.today().year)

    def test_percentages_tellen_op_tot_honderd(self):
        van_ee = Klus.objects.create(naam="Kristal", soort=Klus.Soort.VAN_EE)
        # 42,4% + 49,5% + 8,1%: los afgerond 42 + 50 + 8, met andere getallen 101
        self.blok(self.sam, self.tuin, date(2026, 3, 2), 8, 15)      # 420 min
        self.blok(self.sam, self.park, date(2026, 3, 3), 8, 16)      # 480 min
        self.blok(self.sam, van_ee, date(2026, 3, 4), 8, 9)          # 60 min
        self.blok(self.maarten, van_ee, date(2026, 3, 4), 9, 10)     # 60 min
        self.blok(self.maarten, self.park, date(2026, 3, 5), 8, 10)  # 120 min
        soorten = self.cijfers()["soorten"]
        self.assertEqual(sum(s["procent"] for s in soorten), 100)

    def test_begroting_in_een_jaar_dat_voorbij_is(self):
        vorig = date.today().year - 1
        self.blok(self.sam, self.park, date(vorig, 6, 1), 8, 13)
        antwoord = self.client.get(reverse("cijfers"), {"jaar": vorig})
        # alleen de klus met uren in dat jaar; de lopende klus zonder uren niet
        self.assertEqual([r["klus"] for r in antwoord.context["begroting"]], [self.park])
        html = antwoord.content.decode()
        self.assertIn(f"in {vorig}", html)
        self.assertNotIn("dit jaar", html)

    def test_maandlabel_in_hele_uren(self):
        self.blok(self.sam, self.tuin, date(2026, 3, 2), 8, 12)
        Uurblok.objects.create(medewerker=self.sam, klus=self.tuin, datum=date(2026, 3, 3), begintijd=time(8), eindtijd=time(8, 15))
        self.assertEqual(self.cijfers()["maanden"][2]["uren"], "4")
