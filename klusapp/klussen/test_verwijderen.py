"""Klus verwijderen, onderaan Klus bewerken (Maarten, 09-12-2026)."""
import shutil
import tempfile
from datetime import date, time
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from medewerkers.models import Medewerker
from uren.models import Klusdag, Uurblok

from .models import Bijlage, Klus, Notitie

MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=MEDIA)
class KlusVerwijderenTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(MEDIA, ignore_errors=True)

    def setUp(self):
        self.klus = Klus.objects.create(naam="Dubbel aangemaakt")
        self.url = reverse("klus_verwijderen", args=[self.klus.pk])

    def test_eigenaar_verwijdert_klus_met_bijlagen_notities_en_planning(self):
        bijlage = Bijlage.objects.create(
            klus=self.klus, toegevoegd_door=self.maarten,
            bestand=SimpleUploadedFile("tekening.pdf", b"%PDF-1.4 test"),
        )
        pad = Path(bijlage.bestand.path)
        self.assertTrue(pad.exists())
        Notitie.objects.create(klus=self.klus, geschreven_door=self.maarten, tekst="Hallo")
        Klusdag.objects.create(klus=self.klus, datum=date(2026, 12, 10))
        self.client.force_login(self.maarten)
        with self.captureOnCommitCallbacks(execute=True):
            antwoord = self.client.post(self.url)
        self.assertRedirects(antwoord, reverse("klussen"), fetch_redirect_response=False)
        self.assertFalse(Klus.objects.filter(pk=self.klus.pk).exists())
        self.assertFalse(Bijlage.objects.filter(pk=bijlage.pk).exists())
        self.assertFalse(pad.exists())

    def test_niet_met_uren(self):
        Uurblok.objects.create(
            medewerker=self.sam, klus=self.klus, datum=date(2026, 12, 1), begintijd=time(8), eindtijd=time(12)
        )
        self.client.force_login(self.maarten)
        antwoord = self.client.post(self.url)
        self.assertRedirects(antwoord, reverse("klus_bewerken", args=[self.klus.pk]), fetch_redirect_response=False)
        self.assertTrue(Klus.objects.filter(pk=self.klus.pk).exists())
        bewerken = self.client.get(reverse("klus_bewerken", args=[self.klus.pk]))
        self.assertContains(bewerken, "Verwijderen kan niet")
        self.assertNotContains(bewerken, self.url)

    def test_medewerker_mag_niet(self):
        self.client.force_login(self.sam)
        self.client.post(self.url)
        self.assertTrue(Klus.objects.filter(pk=self.klus.pk).exists())

    def test_alleen_post(self):
        self.client.force_login(self.maarten)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        self.assertTrue(Klus.objects.filter(pk=self.klus.pk).exists())

    def test_knop_op_bewerken_niet_op_nieuw(self):
        self.client.force_login(self.maarten)
        self.assertContains(self.client.get(reverse("klus_bewerken", args=[self.klus.pk])), self.url)
        self.assertNotContains(self.client.get(reverse("klus_nieuw")), "Klus verwijderen")
