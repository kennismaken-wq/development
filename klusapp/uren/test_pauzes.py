"""Pauzes: vanzelf bij het eerste blok van de dag, verschuifbaar, en wat
erin valt gaat van de uren af (uren/pauzes.py)."""
from datetime import date, time

from django.test import TestCase
from django.urls import reverse

from klussen.models import Klus
from medewerkers.models import Medewerker

from . import cijfers, export, totalen
from .models import Pauze, Uurblok

DAG = date(2026, 12, 3)


class PauzeTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        cls.lot = Medewerker.objects.create_user("lot", password="x", first_name="Lot")
        cls.klus = Klus.objects.create(naam="Tuin Vermeer")
        cls.ander = Klus.objects.create(naam="Haag Dijkweg")

    def setUp(self):
        self.client.force_login(self.sam)

    def schrijf(self, van, tot, klus=None, dag=DAG):
        return self.client.post(
            f"{reverse('uurblok_nieuw')}?dag={dag.isoformat()}",
            {"klus": (klus or self.klus).pk, "datum": dag.isoformat(), "begintijd": van, "eindtijd": tot},
        )

    def blok(self, van):
        return Uurblok.objects.get(medewerker=self.sam, datum=DAG, begintijd=van)

    def pauzetijden(self, wie=None, dag=DAG):
        return [
            (p.begintijd, p.eindtijd)
            for p in Pauze.objects.filter(medewerker=wie or self.sam, datum=dag).order_by("begintijd")
        ]

    def test_eerste_blok_krijgt_twee_pauzes_en_een_uur_eraf(self):
        self.schrijf("07:00", "16:00")
        self.assertEqual(self.pauzetijden(), [(time(10, 0), time(10, 30)), (time(13, 0), time(13, 30))])
        blok = self.blok(time(7, 0))
        self.assertEqual(blok.pauze_minuten, 60)
        self.assertEqual(blok.duur_minuten, 8 * 60)

    def test_tweede_blok_maakt_geen_nieuwe_pauzes_maar_krijgt_wel_aftrek(self):
        self.schrijf("07:00", "12:00")
        self.assertEqual(self.blok(time(7, 0)).pauze_minuten, 30)
        self.schrijf("12:00", "16:00", klus=self.ander)
        self.assertEqual(len(self.pauzetijden()), 2)
        self.assertEqual(self.blok(time(12, 0)).pauze_minuten, 30)

    def test_weggehaalde_pauze_komt_niet_terug(self):
        self.schrijf("07:00", "12:00")
        pauze = Pauze.objects.get(medewerker=self.sam, begintijd=time(13, 0))
        self.client.post(reverse("pauze_verwijderen", args=[pauze.pk]))
        self.schrijf("12:00", "16:00")
        self.assertEqual(self.pauzetijden(), [(time(10, 0), time(10, 30))])
        self.assertEqual(self.blok(time(12, 0)).pauze_minuten, 0)

    def test_verschuiven_naar_ander_blok(self):
        self.schrijf("07:00", "11:00")
        self.schrijf("11:00", "16:00", klus=self.ander)
        ochtend = Pauze.objects.get(medewerker=self.sam, begintijd=time(10, 0))
        antwoord = self.client.post(
            reverse("pauze_bewerken", args=[ochtend.pk]),
            {"pauze-datum": DAG.isoformat(), "pauze-begintijd": "11:30", "pauze-eindtijd": "12:00"},
        )
        self.assertEqual(antwoord.status_code, 302)
        self.assertEqual(self.blok(time(7, 0)).pauze_minuten, 0)
        self.assertEqual(self.blok(time(11, 0)).pauze_minuten, 60)

    def test_pauze_over_twee_blokken_trekt_van_allebei_af(self):
        self.schrijf("07:00", "10:15")
        self.schrijf("10:15", "12:00", klus=self.ander)
        self.assertEqual(self.blok(time(7, 0)).pauze_minuten, 15)
        self.assertEqual(self.blok(time(10, 15)).pauze_minuten, 15)

    def test_blok_verschuiven_herberekent(self):
        self.schrijf("07:00", "09:00")
        blok = self.blok(time(7, 0))
        self.assertEqual(blok.pauze_minuten, 0)
        blok.eindtijd = time(10, 30)
        blok.save()
        self.assertEqual(blok.pauze_minuten, 30)
        self.assertEqual(Uurblok.objects.get(pk=blok.pk).duur_minuten, 3 * 60)

    def test_laatste_blok_weg_haalt_de_pauzes_mee(self):
        self.schrijf("07:00", "16:00")
        self.client.post(reverse("uurblok_verwijderen", args=[self.blok(time(7, 0)).pk]))
        self.assertEqual(self.pauzetijden(), [])
        # En bij nieuwe uren komen ze dan gewoon terug.
        self.schrijf("08:00", "15:00")
        self.assertEqual(len(self.pauzetijden()), 2)

    def test_overlappende_pauzes_niet_dubbel_en_geweigerd(self):
        self.schrijf("07:00", "16:00")
        antwoord = self.client.post(
            reverse("pauze_nieuw"),
            {"pauze-datum": DAG.isoformat(), "pauze-begintijd": "10:15", "pauze-eindtijd": "10:45"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
        )
        self.assertEqual(antwoord.status_code, 400)
        self.assertIn("al pauze", antwoord.content.decode())
        # Al zou er toch een dubbele staan (beheerscherm): niet twee keer eraf.
        Pauze.objects.create(medewerker=self.sam, datum=DAG, begintijd=time(10, 15), eindtijd=time(10, 45))
        self.assertEqual(self.blok(time(7, 0)).pauze_minuten, 75)

    def test_te_lange_pauze_geweigerd(self):
        self.schrijf("07:00", "16:00")
        self.client.post(
            reverse("pauze_nieuw"),
            {"pauze-datum": DAG.isoformat(), "pauze-begintijd": "10:00", "pauze-eindtijd": "15:00"},
        )
        self.assertEqual(len(self.pauzetijden()), 2)

    def test_andermans_pauze_niet_aan_te_passen(self):
        self.client.force_login(self.lot)
        self.schrijf("07:00", "16:00")
        pauze = Pauze.objects.filter(medewerker=self.lot).first()
        self.client.force_login(self.sam)
        antwoord = self.client.post(reverse("pauze_verwijderen", args=[pauze.pk]))
        self.assertEqual(antwoord.status_code, 404)
        self.assertEqual(len(self.pauzetijden(wie=self.lot)), 2)

    def test_agenda_toont_pauzes_en_nettototaal(self):
        self.schrijf("07:00", "16:00")
        antwoord = self.client.get(reverse("mijn_uren"), {"dag": DAG.isoformat()})
        self.assertContains(antwoord, "Pauze 10:00–10:30")
        self.assertContains(antwoord, 'id="pauze-venster"')
        self.assertEqual(antwoord.context["totaal_waarde"], "8")
        # Het urenformulier houdt zijn eigen ids (kalender.js zoekt id_begintijd).
        self.assertContains(antwoord, 'id="id_begintijd"', count=1)

    def test_sommen_rekenen_zonder_pauze(self):
        self.schrijf("07:00", "16:00")
        blokken = list(Uurblok.objects.select_related("medewerker", "klus"))
        blad = export.werkboek_bouwen(blokken, "Uren").active
        rij = next(blad.iter_rows(min_row=2, values_only=True))
        self.assertEqual(rij[7], 8)
        self.assertEqual(rij[10], 60)
        self.assertEqual(totalen.totaal_en_week(self.sam, DAG, DAG), {"totaal": "8", "week": "8"})
        self.assertEqual(totalen.per_medewerker_op_klus(self.klus)[0]["minuten"], 8 * 60)
        overzicht = cijfers.jaaroverzicht(DAG.year, is_dit_jaar=False)
        self.assertIn("8", str(overzicht))
