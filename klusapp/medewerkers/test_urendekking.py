"""Ons team (vroeger de lijst Medewerkers): dagen ingepland, dagen gelogd en welke ingeplande dagen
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

    def test_ons_team_toont_deze_maand_onder_de_foto(self):
        self.uren(date(2026, 11, 30))
        self.plan(date(2026, 11, 27))  # vorige maand: telt hier niet
        self.plan(date(2026, 12, 1))
        self.plan(date(2026, 12, 2))
        self.uren(date(2026, 12, 2))
        self.client.force_login(self.maarten)
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            antwoord = self.client.get(reverse("team"))
        self.assertContains(antwoord, "1 mist · 1/2")
        self.assertContains(antwoord, "Nieuwe medewerker")

    def test_niets_ingepland_geen_label(self):
        self.uren(date(2026, 11, 30))
        self.client.force_login(self.maarten)
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            antwoord = self.client.get(reverse("team"))
        self.assertNotContains(antwoord, 'class="teamtegel-dekking')

    def test_medewerker_ziet_geen_stand(self):
        self.plan(date(2026, 12, 1))
        self.uren(date(2026, 11, 30))
        self.client.force_login(self.sam)
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            antwoord = self.client.get(reverse("team"))
            persoon = self.client.get(reverse("team_persoon", args=[self.sam.pk]))
        self.assertNotContains(antwoord, "teamtegel-dekking")
        self.assertNotContains(antwoord, "Nieuwe medewerker")
        self.assertNotContains(persoon, "Ontbreekt nog")

    def test_persoon_toont_wat_ontbreekt_en_van_eerder(self):
        self.uren(date(2026, 11, 2))
        self.plan(date(2026, 11, 27))
        self.plan(date(2026, 12, 1))
        Medewerker.objects.filter(pk=self.maarten.pk).update(mag_meekijken=True)
        self.client.force_login(Medewerker.objects.get(pk=self.maarten.pk))
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            antwoord = self.client.get(reverse("team_persoon", args=[self.sam.pk]))
        self.assertContains(antwoord, "Ontbreekt nog")
        self.assertContains(antwoord, "di 1 dec")
        self.assertContains(antwoord, "Van eerder nog 1 dag zonder uren")
        self.assertContains(antwoord, "vr 27 nov 2026")
        self.assertContains(antwoord, "Kijk mee als Sam</button>", html=False)
        # Per dag een knop die meteen naar die dag in zijn uren gaat.
        self.assertContains(antwoord, 'name="dag" value="2026-12-01"', html=False)
        self.assertContains(antwoord, 'name="dag" value="2026-11-27"', html=False)
        # Met iets dat mist opent de pagina meteen op Klussen.
        self.assertContains(antwoord, 'class="tabblad actief" data-tab="klussen"')

    def test_deze_maand_met_vanaf(self):
        self.uren(date(2026, 11, 2))
        self.plan(date(2026, 11, 27))
        self.plan(date(2026, 12, 1))
        d = urendekking([self.sam], VANDAAG, vanaf=date(2026, 12, 1))[self.sam.pk]
        self.assertEqual((d["sinds"], d["ingepland"], d["ingevuld"]), (date(2026, 12, 1), 1, 0))

    def test_invullen_brengt_je_naar_die_dag(self):
        Medewerker.objects.filter(pk=self.maarten.pk).update(mag_meekijken=True)
        self.client.force_login(Medewerker.objects.get(pk=self.maarten.pk))
        antwoord = self.client.post(reverse("wissel_naar", args=[self.sam.pk]), {"dag": "2026-12-01"})
        self.assertRedirects(antwoord, reverse("mijn_uren") + "?dag=2026-12-01", fetch_redirect_response=False)
        self.client.post(reverse("wissel_terug"))
        # Geen geldige datum: gewoon naar het startscherm, nooit ergens anders heen.
        antwoord = self.client.post(reverse("wissel_naar", args=[self.sam.pk]), {"dag": "https://elders.nl"})
        self.assertRedirects(antwoord, reverse("start"), fetch_redirect_response=False)


class GeenUrenNodigTest(TestCase):
    """Een dag uit "Ontbreekt nog" rechtzetten (team.views.geen_uren_nodig)."""

    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        cls.klus = Klus.objects.create(naam="Tuin Vermeer")

    def setUp(self):
        Uurblok.objects.create(medewerker=self.sam, klus=self.klus, datum=date(2026, 11, 2),
                               begintijd=time(7), eindtijd=time(15))
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=date(2026, 12, 1))
        self.client.force_login(self.maarten)

    def post(self, keuze, datum="2026-12-01"):
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            return self.client.post(reverse("team_geen_uren", args=[self.sam.pk]), {"datum": datum, "keuze": keuze})

    def missend(self):
        return urendekking([self.sam], VANDAAG)[self.sam.pk]["missend"]

    def test_knop_staat_bij_elke_dag(self):
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            antwoord = self.client.get(reverse("team_persoon", args=[self.sam.pk]))
        self.assertContains(antwoord, 'data-datum="2026-12-01"')
        self.assertContains(antwoord, 'value="niet_ingezet"')

    def test_was_ziek(self):
        from uren.models import Aanwezigheid
        antwoord = self.post("afwezig:ziek")
        self.assertRedirects(antwoord, reverse("team_persoon", args=[self.sam.pk]), fetch_redirect_response=False)
        registratie = Aanwezigheid.objects.get(medewerker=self.sam, datum=date(2026, 12, 1))
        self.assertEqual((registratie.aanwezig, registratie.reden), (False, "ziek"))
        self.assertEqual(self.missend(), [])

    def test_uit_de_planning(self):
        from uren.models import Aanwezigheid
        self.post("niet_ingezet")
        self.assertFalse(Inzet.objects.filter(medewerker=self.sam, datum=date(2026, 12, 1)).exists())
        self.assertFalse(Aanwezigheid.objects.exists())
        self.assertEqual(self.missend(), [])

    def test_niet_voor_vandaag_of_onzin(self):
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=VANDAAG)
        self.post("niet_ingezet", datum=VANDAAG.isoformat())
        self.post("afwezig:feest")
        self.post("niet_ingezet", datum="gisteren")
        self.assertEqual(Inzet.objects.filter(medewerker=self.sam).count(), 2)

    def test_alleen_de_eigenaar(self):
        self.client.force_login(self.sam)
        self.assertEqual(self.post("niet_ingezet").status_code, 404)
        self.assertTrue(Inzet.objects.filter(medewerker=self.sam, datum=date(2026, 12, 1)).exists())
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            pagina = self.client.get(reverse("team_persoon", args=[self.sam.pk]))
        self.assertNotContains(pagina, "Geen uren nodig")


class StartschermMistUrenTest(TestCase):
    """Startscherm van de medewerker: dagen zonder uren rood, met een rode
    knop naar de oudste daarvan (Thijmen, 16-12-2026)."""

    @classmethod
    def setUpTestData(cls):
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        cls.klus = Klus.objects.create(naam="Tuin Vermeer")

    def start(self):
        self.client.force_login(self.sam)
        with patch("django.utils.timezone.localdate", return_value=VANDAAG):
            return self.client.get(reverse("start"))

    def test_rood_en_knop_naar_de_oudste_dag(self):
        Uurblok.objects.create(medewerker=self.sam, klus=self.klus, datum=date(2026, 11, 2),
                               begintijd=time(7), eindtijd=time(15))
        for dag in (date(2026, 12, 1), date(2026, 12, 3)):
            Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=dag)
        antwoord = self.start()
        self.assertContains(antwoord, "Je mist uren op 2 dagen. Vul ze direct in.")
        self.assertContains(antwoord, 'class="maandwidget-mist"')
        self.assertContains(antwoord, reverse("mijn_uren") + "?dag=2026-12-01")
        rood = [cel["datum"] for week in antwoord.context["maandwidget"]["weken"] for cel in week if cel["mist"]]
        self.assertEqual(rood, [date(2026, 12, 1), date(2026, 12, 3)])

    def test_alles_ingevuld_geen_balk(self):
        Inzet.objects.create(medewerker=self.sam, klus=self.klus, datum=date(2026, 12, 1))
        Uurblok.objects.create(medewerker=self.sam, klus=self.klus, datum=date(2026, 12, 1),
                               begintijd=time(7), eindtijd=time(15))
        antwoord = self.start()
        self.assertNotContains(antwoord, "Je mist uren")
        self.assertNotContains(antwoord, 'class="maandwidget-mist"')
        self.assertNotContains(antwoord, "heatvak tint-0 mist")
