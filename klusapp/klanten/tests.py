"""Het klantbestand: klanten ontstaan uit de opdrachtgever op een klus, en de
eigenaar vult de contactgegevens aan."""
from datetime import date, time

from django.test import TestCase
from django.urls import reverse

from klussen.models import Klus
from medewerkers.models import Medewerker
from uren.models import Uurblok

from .models import Klant


class KlantTest(TestCase):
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

    def test_klus_maakt_en_hergebruikt_de_klant(self):
        tuin = Klus.objects.create(naam="Tuin", opdrachtgever="Fam. Vermeer")
        vijver = Klus.objects.create(naam="Vijver", opdrachtgever="fam.  vermeer ")
        ander = Klus.objects.create(naam="Park", opdrachtgever="VvE Parkzicht")
        self.assertEqual(Klant.objects.count(), 2)
        self.assertEqual(tuin.klant, vijver.klant)
        self.assertEqual(tuin.klant.naam, "Fam. Vermeer")
        self.assertNotEqual(tuin.klant, ander.klant)

    def test_klus_zonder_opdrachtgever_heeft_geen_klant(self):
        klus = Klus.objects.create(naam="Los")
        self.assertIsNone(klus.klant)
        self.assertEqual(Klant.objects.count(), 0)

    def test_andere_opdrachtgever_op_de_klus_verhangt_hem(self):
        klus = Klus.objects.create(naam="Tuin", opdrachtgever="Jansen")
        oud = klus.klant
        klus.opdrachtgever = "Jansen Monster"
        klus.save()
        self.assertNotEqual(klus.klant, oud)
        self.assertEqual(klus.klant.naam, "Jansen Monster")
        # de oude klant blijft staan, nu zonder klussen
        self.assertFalse(oud.klussen.exists())

    def test_mailadres_van_de_klus_gaat_mee_maar_overschrijft_niet(self):
        Klus.objects.create(naam="Tuin", opdrachtgever="Vermeer", email="a@voorbeeld.nl")
        klant = Klant.objects.get()
        self.assertEqual(klant.email, "a@voorbeeld.nl")
        Klus.objects.create(naam="Vijver", opdrachtgever="Vermeer", email="b@voorbeeld.nl")
        klant.refresh_from_db()
        self.assertEqual(klant.email, "a@voorbeeld.nl")

    def test_klant_hernoemen_hernoemt_de_opdrachtgever_op_zijn_klussen(self):
        klus = Klus.objects.create(naam="Tuin", opdrachtgever="Vermeer")
        antwoord = self.client.post(
            reverse("klant_bewerken", args=[klus.klant.pk]),
            {"naam": "Familie Vermeer", "contactpersoon": "Anna Vermeer", "email": "anna@voorbeeld.nl",
             "telefoon": "06 12345678", "adres": "Dijkweg 12", "postcode": "2676 AB", "plaats": "Maasdijk", "notitie": ""},
        )
        self.assertRedirects(antwoord, klus.klant.get_absolute_url())
        klus.refresh_from_db()
        self.assertEqual(klus.opdrachtgever, "Familie Vermeer")
        self.assertEqual(klus.klant.contactpersoon, "Anna Vermeer")
        # en de klus opnieuw opslaan maakt geen tweede klant
        klus.save()
        self.assertEqual(Klant.objects.count(), 1)

    def test_twee_klanten_met_dezelfde_naam_kan_niet(self):
        Klus.objects.create(naam="Tuin", opdrachtgever="Vermeer")
        ander = Klus.objects.create(naam="Park", opdrachtgever="Parkzicht").klant
        antwoord = self.client.post(reverse("klant_nieuw"), {"naam": "  vermeer"})
        self.assertContains(antwoord, "Er is al een klant met de naam Vermeer.")
        antwoord = self.client.post(reverse("klant_bewerken", args=[ander.pk]), {"naam": "VERMEER"})
        self.assertContains(antwoord, "Er is al een klant met de naam Vermeer.")
        self.assertEqual(Klant.objects.count(), 2)

    def test_lijst_zoeken_en_aantallen(self):
        Klus.objects.create(naam="Tuin", opdrachtgever="Vermeer")
        Klus.objects.create(naam="Vijver", opdrachtgever="Vermeer", actief=False)
        Klus.objects.create(naam="Park", opdrachtgever="Parkzicht")
        Klant.objects.filter(naam="Parkzicht").update(plaats="Naaldwijk")
        antwoord = self.client.get(reverse("klanten"))
        rijen = {k.naam: (k.aantal_klussen, k.aantal_lopend) for k in antwoord.context["klanten"]}
        self.assertEqual(rijen, {"Vermeer": (2, 1), "Parkzicht": (1, 1)})
        self.assertEqual([k.naam for k in self.client.get(reverse("klanten"), {"q": "naaldw"}).context["klanten"]], ["Parkzicht"])
        self.assertContains(self.client.get(reverse("klanten"), {"q": "xyz"}), "Niets gevonden")

    def test_kaart_toont_klussen_en_uren(self):
        tuin = Klus.objects.create(naam="Tuin", opdrachtgever="Vermeer", gefactureerd=True)
        Klus.objects.create(naam="Vijver", opdrachtgever="Vermeer")
        Uurblok.objects.create(medewerker=self.sam, klus=tuin, datum=date(2026, 3, 2), begintijd=time(8), eindtijd=time(12, 30))
        antwoord = self.client.get(tuin.klant.get_absolute_url())
        self.assertEqual(antwoord.context["totaal_uren"], "4,5")
        self.assertEqual({k.naam: k.uren for k in antwoord.context["klussen"]}, {"Tuin": "4,5", "Vijver": "0"})
        self.assertContains(antwoord, "gefactureerd-badge")

    def test_verwijderen_alleen_zonder_klussen(self):
        klus = Klus.objects.create(naam="Tuin", opdrachtgever="Vermeer")
        self.client.post(reverse("klant_verwijderen", args=[klus.klant.pk]))
        self.assertEqual(Klant.objects.count(), 1)
        leeg = Klant.objects.create(naam="Leeg")
        self.client.post(reverse("klant_verwijderen", args=[leeg.pk]))
        self.assertFalse(Klant.objects.filter(pk=leeg.pk).exists())
        self.assertEqual(self.client.get(reverse("klant_verwijderen", args=[klus.klant.pk])).status_code, 405)

    def test_dossier_linkt_naar_de_klant_voor_de_eigenaar(self):
        klus = Klus.objects.create(naam="Tuin", opdrachtgever="Vermeer")
        link = f'href="{klus.klant.get_absolute_url()}"'
        self.assertContains(self.client.get(klus.get_absolute_url()), link)
        self.client.force_login(self.sam)
        antwoord = self.client.get(klus.get_absolute_url())
        self.assertNotContains(antwoord, link)
        self.assertContains(antwoord, "Vermeer")

    def test_alleen_de_eigenaar(self):
        klant = Klant.objects.create(naam="Vermeer")
        self.client.force_login(self.sam)
        for naam, args in [("klanten", []), ("klant_nieuw", []), ("klant_detail", [klant.pk]), ("klant_bewerken", [klant.pk])]:
            self.assertEqual(self.client.get(reverse(naam, args=args)).status_code, 404, naam)
        self.assertEqual(self.client.post(reverse("klant_verwijderen", args=[klant.pk])).status_code, 404)
        self.assertNotIn(f'href="{reverse("klanten")}"', self.client.get(reverse("start")).content.decode())
        self.client.force_login(self.maarten)
        self.assertIn(f'href="{reverse("klanten")}"', self.client.get(reverse("start")).content.decode())

    def test_nieuwe_klus_vanaf_de_klantkaart_vult_de_opdrachtgever_in(self):
        antwoord = self.client.get(reverse("klus_nieuw"), {"opdrachtgever": "Fam. Vermeer"})
        self.assertContains(antwoord, 'value="Fam. Vermeer"')


class MigratieTest(TestCase):
    """De stap die bestaande klussen aan klanten hangt, los aangeroepen."""

    def test_bestaande_klussen_krijgen_een_klant(self):
        import importlib

        from django.apps import apps

        a = Klus.objects.create(naam="Tuin", opdrachtgever="Fam. Vermeer", email="a@voorbeeld.nl")
        b = Klus.objects.create(naam="Vijver", opdrachtgever="FAM. VERMEER")
        c = Klus.objects.create(naam="Los")
        # terug naar de stand van vóór de migratie
        Klus.objects.update(klant=None)
        Klant.objects.all().delete()
        importlib.import_module("klussen.migrations.0020_klus_klant").maak_klanten(apps, None)
        for klus in (a, b, c):
            klus.refresh_from_db()
        self.assertEqual(Klant.objects.count(), 1)
        self.assertEqual(a.klant, b.klant)
        self.assertEqual(a.klant.naam, "Fam. Vermeer")
        self.assertEqual(a.klant.email, "a@voorbeeld.nl")
        self.assertIsNone(c.klant)
