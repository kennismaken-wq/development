"""De afspraak per klus (afrekening, factuurperiode, begrote uren), het
vinkje Gefactureerd en de twee factuurfilters op de klussenlijst."""
from datetime import date, time

from django.test import TestCase
from django.urls import reverse

from medewerkers.models import Medewerker
from uren.models import Uurblok

from .forms import KlusForm
from .models import Klus


class AfspraakTest(TestCase):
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

    def namen(self, **filters):
        return [k.naam for k in self.client.get(reverse("klussen"), filters).context["klussen"]]

    def test_nieuwe_klus_krijgt_de_afspraak_van_zijn_soort(self):
        aanleg = Klus.objects.create(naam="Tuin", soort=Klus.Soort.AANLEG)
        onderhoud = Klus.objects.create(naam="Park", soort=Klus.Soort.ONDERHOUD)
        van_ee = Klus.objects.create(naam="Kristal", soort=Klus.Soort.VAN_EE)
        self.assertEqual((aanleg.afrekening, aanleg.factuurperiode), ("vaste_prijs", "oplevering"))
        self.assertEqual((onderhoud.afrekening, onderhoud.factuurperiode), ("op_uren", "maand"))
        self.assertEqual((van_ee.afrekening, van_ee.factuurperiode), ("op_uren", "oplevering"))
        self.assertFalse(aanleg.gefactureerd)

    def test_een_uitzondering_blijft_staan(self):
        klus = Klus.objects.create(naam="Tuin", afrekening="op_uren", factuurperiode="kwartaal")
        klus.save()
        klus.refresh_from_db()
        self.assertEqual((klus.afrekening, klus.factuurperiode), ("op_uren", "kwartaal"))

    def formulier(self, **extra):
        gegevens = {
            "soort": "aanleg", "opdrachtgever": "Fam. Vermeer", "naam": "Tuin Vermeer",
            "startdatum": "2026-03-02", "actief": "True", "kleur": "#95BF1D",
        }
        gegevens.update(extra)
        return KlusForm(gegevens)

    def test_formulier_vult_de_standaard_in_als_niets_is_gekozen(self):
        formulier = self.formulier()
        self.assertTrue(formulier.is_valid(), formulier.errors)
        klus = formulier.save()
        self.assertEqual((klus.afrekening, klus.factuurperiode), ("vaste_prijs", "oplevering"))
        self.assertFalse(klus.gefactureerd)

    def test_formulier_bewaart_keuze_begroting_en_gefactureerd(self):
        formulier = self.formulier(
            afrekening="op_uren", factuurperiode="maand", begrote_uren="120", gefactureerd="on", actief="False"
        )
        self.assertTrue(formulier.is_valid(), formulier.errors)
        klus = formulier.save()
        self.assertEqual((klus.afrekening, klus.factuurperiode, klus.begrote_uren), ("op_uren", "maand", 120))
        # gefactureerd staat los van actief/afgerond
        self.assertTrue(klus.gefactureerd)
        self.assertFalse(klus.actief)

    def test_dossier_toont_de_afspraak_alleen_aan_de_eigenaar(self):
        klus = Klus.objects.create(naam="Tuin", begrote_uren=80, gefactureerd=True)
        html = self.client.get(klus.get_absolute_url()).content.decode()
        self.assertIn("Vaste prijs · bij oplevering · 80 uur begroot", html)
        self.assertIn("gefactureerd-badge", html)
        self.client.force_login(self.sam)
        html = self.client.get(klus.get_absolute_url()).content.decode()
        self.assertNotIn("Vaste prijs", html)
        self.assertNotIn("gefactureerd-badge", html)

    def test_filter_op_gefactureerd(self):
        Klus.objects.create(naam="Betaald", gefactureerd=True)
        Klus.objects.create(naam="Open")
        self.assertEqual(sorted(self.namen()), ["Betaald", "Open"])
        self.assertEqual(self.namen(factuur="nee"), ["Open"])
        self.assertEqual(self.namen(factuur="ja"), ["Betaald"])

    def test_filter_uren_sinds_een_datum(self):
        oud = Klus.objects.create(naam="Oud werk")
        nieuw = Klus.objects.create(naam="Nieuw werk")
        Klus.objects.create(naam="Geen uren")
        Uurblok.objects.create(medewerker=self.sam, klus=oud, datum=date(2026, 9, 1), begintijd=time(8), eindtijd=time(12))
        Uurblok.objects.create(medewerker=self.sam, klus=nieuw, datum=date(2026, 11, 3), begintijd=time(8), eindtijd=time(12))
        self.assertEqual(self.namen(sinds="2026-11-01"), ["Nieuw werk"])
        self.assertEqual(self.namen(sinds="2026-11-03"), ["Nieuw werk"])
        self.assertEqual(sorted(self.namen(sinds="2026-08-01")), ["Nieuw werk", "Oud werk"])
        # een onleesbare datum filtert niet
        self.assertEqual(len(self.namen(sinds="morgen")), 3)
        html = self.client.get(reverse("klussen"), {"sinds": "2027-01-01"}).content.decode()
        self.assertIn("Geen klussen met deze filters.", html)

    def test_medewerker_heeft_de_factuurfilters_niet(self):
        Klus.objects.create(naam="Betaald", gefactureerd=True)
        Klus.objects.create(naam="Open")
        self.client.force_login(self.sam)
        antwoord = self.client.get(reverse("klussen"), {"factuur": "ja", "sinds": "2030-01-01"})
        self.assertEqual(len(antwoord.context["klussen"]), 2)
        html = antwoord.content.decode()
        self.assertNotIn('name="factuur"', html)
        self.assertNotIn("gefactureerd-badge", html)

    def test_formulier_geeft_de_standaard_per_soort_mee(self):
        # klusformulier.js zet de pillen op wat bij de gekozen soort hoort
        antwoord = self.client.get(reverse("klus_nieuw"))
        self.assertEqual(antwoord.context["standaard_afspraak"]["onderhoud"], ["op_uren", "maand"])
        self.assertIn('id="standaard-afspraak"', antwoord.content.decode())
