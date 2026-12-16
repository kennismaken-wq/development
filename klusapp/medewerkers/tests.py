import re
import re
from datetime import date, time, timedelta
from io import StringIO
from unittest.mock import patch

from django.core import mail
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from klussen.models import Klus
from uren.models import Uurblok

from .models import Medewerker


def tegeltitels(html):
    return re.findall(r'class="titel">([^<]+)<', html)



def versie_van(client, adres):
    """Het verborgen versieveld (B17) zoals de browser het van de pagina meekrijgt.
    Zonder dat veld weigert een bewerkformulier op te slaan."""
    return re.search(r'name="versie" value="([^"]*)"', client.get(adres).content.decode()).group(1)


class StartschermTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.eigenaar = Medewerker.objects.create_user(
            "maarten", password="test1234", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.medewerker = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )

    def test_uitgelogd_naar_inloggen(self):
        antwoord = self.client.get(reverse("start"))
        self.assertEqual(antwoord.status_code, 302)
        self.assertIn(reverse("inloggen"), antwoord.headers["Location"])

    def test_eigenaar_ziet_aanwezigheid_als_extra_navigatietegel(self):
        # Aanwezigheid is de enige tegel die naast de vaste vijf nog in de
        # balk zelf staat; de eigenaar checkt dat scherm dagelijks.
        self.client.force_login(self.eigenaar)
        titels = tegeltitels(self.client.get(reverse("start")).content.decode())
        self.assertIn("Aanwezigheid", titels)
        self.assertIn("Loonstrook", titels)
        # Weekoverzicht, Urenexport en Beheer staan niet meer in de balk zelf
        # maar op het profielscherm, zie ProfielschermTest hieronder.
        for verplaatst in ("Weekoverzicht", "Urenexport", "Beheer"):
            self.assertNotIn(verplaatst, titels)

    def test_medewerker_ziet_geen_beheerderstegels(self):
        self.client.force_login(self.medewerker)
        titels = tegeltitels(self.client.get(reverse("start")).content.decode())
        self.assertIn("Uren schrijven", titels)
        self.assertIn("Mijn profiel", titels)
        self.assertIn("Loonstrook", titels)
        for verboden in ("Weekoverzicht", "Beheer", "Urenexport"):
            self.assertNotIn(verboden, titels)

    def test_medewerker_aanwezigheid_wijst_naar_zijn_eigen_dagen(self):
        # Sinds 01-10-2026 ziet een medewerker zijn eigen aanwezigheid, niet
        # de werkplanning van iedereen.
        self.client.force_login(self.medewerker)
        html = self.client.get(reverse("start")).content.decode()
        self.assertIn(f'href="{reverse("mijn_aanwezigheid")}"', html)
        self.assertNotIn(f'href="{reverse("aanwezigheid")}"', html)

    def test_loonstrook_op_android_direct_naar_loondossier(self):
        self.client.force_login(self.medewerker)
        antwoord = self.client.get(
            reverse("loonstrook"),
            headers={"user-agent": "Mozilla/5.0 (Linux; Android 14; Pixel 8) Chrome/120 Mobile"},
        )
        # Android opent de app zelf bij elk adres van mijn.loondossier.nl
        self.assertEqual(antwoord.status_code, 302)
        self.assertEqual(antwoord.headers["Location"], "https://mijn.loondossier.nl/Aanmelden")

    def test_loonstrook_op_een_computer_direct_naar_de_website(self):
        self.client.force_login(self.medewerker)
        antwoord = self.client.get(
            reverse("loonstrook"),
            headers={"user-agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/120"},
        )
        self.assertEqual(antwoord.status_code, 302)
        self.assertEqual(antwoord.headers["Location"], "https://mijn.loondossier.nl/Aanmelden")

    def test_loonstrook_op_iphone_laat_kiezen(self):
        self.client.force_login(self.medewerker)
        antwoord = self.client.get(
            reverse("loonstrook"),
            headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1"},
        )
        # iOS opent de app alleen als iemand zelf op de link tikt, en alleen
        # voor het pad /open-app/
        self.assertEqual(antwoord.status_code, 200)
        self.assertContains(antwoord, "https://mijn.loondossier.nl/open-app/")
        self.assertContains(antwoord, "https://mijn.loondossier.nl/Aanmelden")

    def test_loonstrook_vereist_inloggen(self):
        antwoord = self.client.get(reverse("loonstrook"))
        self.assertEqual(antwoord.status_code, 302)
        self.assertIn(reverse("inloggen"), antwoord.headers["Location"])

    def test_geen_uren_toont_lege_staat(self):
        self.client.force_login(self.medewerker)
        self.assertContains(self.client.get(reverse("start")), "Nog geen uren geschreven")

    def test_klus_met_uren_staat_op_het_startscherm(self):
        klus = Klus.objects.create(naam="Tuin Vermeer")
        Uurblok.objects.create(
            medewerker=self.medewerker, klus=klus, datum=date.today(), begintijd=time(8), eindtijd=time(12)
        )
        self.client.force_login(self.medewerker)
        self.assertContains(self.client.get(reverse("start")), "Tuin Vermeer")

    def test_klus_van_weken_terug_staat_ook_nog_op_het_startscherm(self):
        # Niet beperkt tot deze week: de klussenslider toont elke klus waar
        # je ooit uren op hebt geschreven, met de meest recente vooraan.
        klus = Klus.objects.create(naam="Oude klus")
        weken_terug = date.today() - timedelta(days=14)
        Uurblok.objects.create(
            medewerker=self.medewerker, klus=klus, datum=weken_terug, begintijd=time(8), eindtijd=time(12)
        )
        self.client.force_login(self.medewerker)
        self.assertContains(self.client.get(reverse("start")), "Oude klus")

    def test_klus_met_recentste_uren_staat_vooraan(self):
        oude_klus = Klus.objects.create(naam="Klus A")
        nieuwe_klus = Klus.objects.create(naam="Klus B")
        Uurblok.objects.create(
            medewerker=self.medewerker,
            klus=oude_klus,
            datum=date.today() - timedelta(days=10),
            begintijd=time(8),
            eindtijd=time(12),
        )
        Uurblok.objects.create(
            medewerker=self.medewerker, klus=nieuwe_klus, datum=date.today(), begintijd=time(8), eindtijd=time(12)
        )
        self.client.force_login(self.medewerker)
        html = self.client.get(reverse("start")).content.decode()
        self.assertLess(html.index("Klus B"), html.index("Klus A"))


class NavigatieTest(TestCase):
    """De zijbalk staat via een context processor op elke pagina, niet
    alleen het startscherm — dat borgen we hier apart van StartschermTest."""

    @classmethod
    def setUpTestData(cls):
        cls.medewerker = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )

    def test_zijbalk_staat_ook_op_een_andere_pagina(self):
        self.client.force_login(self.medewerker)
        titels = tegeltitels(self.client.get(reverse("klussen")).content.decode())
        self.assertIn("Uren schrijven", titels)
        self.assertIn("Klussen", titels)

    def test_uitgelogd_geen_zijbalk_en_geen_foutmelding(self):
        antwoord = self.client.get(reverse("inloggen"))
        self.assertEqual(antwoord.status_code, 200)
        self.assertNotIn('class="sidebar', antwoord.content.decode())


class ProfielschermTest(TestCase):
    """Wie welk onderdeel ziet. De lijst staat sinds 22-09 op het startscherm
    (zie medewerkers/tegels.py: TEGELS en PROFIEL_TEGELS); het profielscherm
    gaat alleen nog over je eigen gegevens."""

    @classmethod
    def setUpTestData(cls):
        cls.eigenaar = Medewerker.objects.create_user(
            "maarten", password="test1234", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.medewerker = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )

    def test_medewerker_ziet_loonstrook_niet_overzichten_of_beheer(self):
        # De onderdelen staan sinds 22-09 op het startscherm, niet meer als
        # "Meer"-lijst op het profiel.
        self.client.force_login(self.medewerker)
        titels = [t["titel"] for t in self.client.get(reverse("start")).context["onderdelen"]]
        self.assertIn("Loonstrook", titels)
        for verboden in ("Urenexport", "Beheer", "Weekoverzicht"):
            self.assertNotIn(verboden, titels)

    def test_eigenaar_ziet_ook_overzichten(self):
        self.client.force_login(self.eigenaar)
        titels = [t["titel"] for t in self.client.get(reverse("start")).context["onderdelen"]]
        self.assertIn("Urenexport", titels)
        self.assertIn("Weekoverzicht", titels)

    def test_loonstrooktegel_gaat_via_de_app_zelf(self):
        # De tegel wijst naar ons eigen adres; daar wordt pas bepaald of
        # iemand naar de app of naar de website moet.
        self.client.force_login(self.medewerker)
        html = self.client.get(reverse("start")).content.decode()
        self.assertIn(f'href="{reverse("loonstrook")}"', html)
        self.assertNotIn("mijn.loondossier.nl", html)

    def test_geen_beheertegel_maar_het_adres_werkt_nog(self):
        # Sinds 29-09-2026 geen tegel meer; het adres blijft voor wie het kent.
        # Tijdelijk mag een eigenaar er nog in, zie Medewerker.save().
        for persoon in (self.eigenaar, self.medewerker):
            self.client.force_login(persoon)
            html = self.client.get(reverse("start")).content.decode()
            self.assertNotIn('href="/beheer/"', html)
        self.client.force_login(self.eigenaar)
        self.assertEqual(self.client.get("/beheer/").status_code, 200)
        self.client.force_login(self.medewerker)
        self.assertNotEqual(self.client.get("/beheer/").status_code, 200)

    def test_uitloggen_staat_op_het_profielscherm(self):
        self.client.force_login(self.medewerker)
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn(f'action="{reverse("uitloggen")}"', html)

    def test_vereist_inloggen(self):
        antwoord = self.client.get(reverse("mijn_profiel"))
        self.assertEqual(antwoord.status_code, 302)
        self.assertIn(reverse("inloggen"), antwoord.headers["Location"])

class MedewerkersBeherenTest(TestCase):
    """Het eigen beheerscherm voor medewerkers, zodat de klant niet in het
    Django-beheerscherm hoeft."""

    def setUp(self):
        self.eigenaar = Medewerker.objects.create_user(
            "maarten", password="test1234", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        self.sam = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )
        self.client.force_login(self.eigenaar)

    def test_medewerker_komt_er_niet_in(self):
        self.client.force_login(self.sam)
        for adres in (
            reverse("medewerkers"),
            reverse("medewerker_nieuw"),
            reverse("medewerker_bewerken", args=[self.eigenaar.pk]),
        ):
            self.assertEqual(self.client.get(adres).status_code, 404, adres)

    def test_eigenaar_maakt_een_medewerker_aan(self):
        antwoord = self.client.post(
            reverse("medewerker_nieuw"),
            {
                "first_name": "Joep", "last_name": "Bakker", "username": "joep",
                "functie": "Hovenier", "telefoon": "", "rol": Medewerker.Rol.MEDEWERKER,
                "kleur": "#5B8FA8", "in_dienst_sinds": "2026-09-01", "vaste_werkdagen": [0, 1, 2],
                "wachtwoord": "tuinbaas2026",
            },
        )
        self.assertEqual(antwoord.status_code, 302)
        joep = Medewerker.objects.get(username="joep")
        self.assertEqual(joep.rol, Medewerker.Rol.MEDEWERKER)
        # en kan er meteen mee inloggen
        self.assertTrue(self.client.login(username="joep", password="tuinbaas2026"))

    def test_eigenaar_kan_geen_wachtwoord_van_een_ander_zetten(self):
        # Sinds 28-09-2026: een wachtwoord wijzigt ieder alleen zelf, op Mijn
        # profiel. Geen knop op het medewerkersscherm, en ook het oude adres
        # bestaat niet meer.
        html = self.client.get(reverse("medewerker_bewerken", args=[self.sam.pk])).content.decode()
        self.assertNotIn("Nieuw wachtwoord instellen", html)
        self.assertNotIn(f"/medewerkers/{self.sam.pk}/wachtwoord/", html)
        antwoord = self.client.post(f"/medewerkers/{self.sam.pk}/wachtwoord/", {"wachtwoord": "nieuwezomer26"})
        self.assertEqual(antwoord.status_code, 404)
        self.sam.refresh_from_db()
        self.assertTrue(self.sam.check_password("test1234"))

    def test_te_zwak_tijdelijk_wachtwoord_wordt_geweigerd(self):
        self.client.post(
            reverse("medewerker_nieuw"),
            {"first_name": "Joep", "username": "joep", "rol": "medewerker",
             "kleur": "#5B8FA8", "wachtwoord": "1234"},
        )
        self.assertFalse(Medewerker.objects.filter(username="joep").exists())

    def test_afgekeurd_formulier_zegt_in_een_popup_wat_er_mis_is(self):
        # 01-10-2026: de melding stond alleen onderaan bij het veld, buiten
        # beeld, en het leek alsof toevoegen niets deed.
        html = self.client.post(
            reverse("medewerker_nieuw"),
            {"first_name": "Sam", "username": "sam", "rol": "medewerker",
             "kleur": "#5B8FA8", "wachtwoord": "tuinbaas2026"},
        ).content.decode()
        self.assertIn('id="gegevens-foutpopup"', html)
        self.assertIn("<strong>Gebruikersnaam:</strong>", html)

    def test_uit_dienst_bewaart_de_persoon(self):
        self.client.post(reverse("medewerker_dienst", args=[self.sam.pk]))
        self.sam.refresh_from_db()
        self.assertIsNotNone(self.sam.uit_dienst_sinds)
        self.assertFalse(self.sam.is_active)
        # de persoon zelf blijft bestaan, met zijn uren en foto's
        self.assertTrue(Medewerker.objects.filter(pk=self.sam.pk).exists())

        # en kan weer terug
        self.client.post(reverse("medewerker_dienst", args=[self.sam.pk]))
        self.sam.refresh_from_db()
        self.assertIsNone(self.sam.uit_dienst_sinds)
        self.assertTrue(self.sam.is_active)

    def test_jezelf_uit_dienst_zetten_kan_niet(self):
        self.client.post(reverse("medewerker_dienst", args=[self.eigenaar.pk]))
        self.eigenaar.refresh_from_db()
        self.assertIsNone(self.eigenaar.uit_dienst_sinds)
        self.assertTrue(self.eigenaar.is_active)

    def test_jezelf_je_rol_afpakken_kan_niet(self):
        # Anders sluit de enige eigenaar zichzelf buiten: daarna komt niemand
        # meer bij dit scherm om het terug te zetten.
        antwoord = self.client.post(
            reverse("medewerker_bewerken", args=[self.eigenaar.pk]),
            {"first_name": "Maarten", "username": "maarten", "rol": Medewerker.Rol.MEDEWERKER,
             "kleur": "#5B8FA8",
             "versie": versie_van(self.client, reverse("medewerker_bewerken", args=[self.eigenaar.pk]))},
        )
        self.assertEqual(antwoord.status_code, 302)  # de rest wordt wél opgeslagen
        self.eigenaar.refresh_from_db()
        self.assertEqual(self.eigenaar.rol, Medewerker.Rol.EIGENAAR)
        self.assertTrue(self.eigenaar.is_staff)

        antwoord = self.client.get(reverse("medewerker_bewerken", args=[self.eigenaar.pk]))
        self.assertContains(antwoord, "Je eigen rol kun je niet wijzigen.")
        # ook na "Gegevens wijzigen" blijft het veld dicht (_gegevens.html)
        self.assertIn("data-blijft-op-slot", antwoord.context["formulier"].fields["rol"].widget.attrs)

    def test_rol_van_een_ander_wijzigen_kan_wel(self):
        antwoord = self.client.post(
            reverse("medewerker_bewerken", args=[self.sam.pk]),
            {"first_name": "Sam", "username": "sam", "rol": Medewerker.Rol.EIGENAAR, "kleur": "#5B8FA8",
             "versie": versie_van(self.client, reverse("medewerker_bewerken", args=[self.sam.pk]))},
        )
        self.assertEqual(antwoord.status_code, 302)
        self.sam.refresh_from_db()
        self.assertEqual(self.sam.rol, Medewerker.Rol.EIGENAAR)
        formulier = self.client.get(reverse("medewerker_bewerken", args=[self.sam.pk])).context["formulier"]
        self.assertFalse(formulier.fields["rol"].disabled)

    def test_de_wachtwoordeisen_staan_bij_het_veld(self):
        # Een eis die je pas leest nadat je hem overtreedt is geen hulp.
        html = self.client.get(reverse("medewerker_nieuw")).content.decode()
        self.assertIn("Minstens 8 tekens", html)
        self.assertIn("Niet alleen cijfers", html)



    def test_oude_lijst_gaat_naar_ons_team(self):
        # Medewerkers is opgegaan in Ons team (16-12-2026).
        self.assertRedirects(self.client.get(reverse("medewerkers")), reverse("team"))


class StarttegelsTest(TestCase):
    """De onderdelen als tegels bovenaan het startscherm."""

    def setUp(self):
        self.eigenaar = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        self.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    def test_medewerker_ziet_zijn_eigen_onderdelen(self):
        self.client.force_login(self.sam)
        html = self.client.get(reverse("start")).content.decode()
        self.assertIn("Uren schrijven", html)
        self.assertIn("Klussen", html)
        for alleen_voor_de_baas in ("Urenexport", "Medewerkers"):
            self.assertNotIn(alleen_voor_de_baas, html)
        # Aanwezigheid wel, maar alleen die van hemzelf (01-10-2026)
        self.assertNotIn(f'href="{reverse("aanwezigheid")}"', html)

    def test_eigenaar_ziet_ook_zijn_eigen_schermen(self):
        # Sinds 22-09 staan de tegels als compacte app-iconen zonder cijfer
        # erbij (zie templates/start.html); alleen de titel is nog te checken.
        self.client.force_login(self.eigenaar)
        html = self.client.get(reverse("start")).content.decode()
        self.assertIn("Ons team", html)
        self.assertNotIn(f'href="{reverse("medewerkers")}"', html)

    def test_vereist_inloggen(self):
        antwoord = self.client.get(reverse("start"))
        self.assertEqual(antwoord.status_code, 302)


class TestgegevensTest(TestCase):
    """Tijdelijke knop die nepmedewerkers met uren aanmaakt."""

    def setUp(self):
        self.eigenaar = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        self.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    def test_medewerker_komt_er_niet_bij(self):
        self.client.force_login(self.sam)
        self.client.post(reverse("testgegevens"), {"week": "2026-09-14"})
        self.assertFalse(Medewerker.objects.filter(username__startswith="demo-").exists())

    def test_aanmaken_geeft_een_week_vol_uren(self):
        self.client.force_login(self.eigenaar)
        self.client.post(reverse("testgegevens"), {"week": "2026-09-16"})

        nep = Medewerker.objects.filter(username__startswith="demo-")
        self.assertEqual(nep.count(), 5)
        blokken = Uurblok.objects.filter(medewerker__in=nep)
        self.assertGreater(blokken.count(), 15)
        # allemaal binnen die ene week, en nooit in het weekend
        for blok in blokken:
            self.assertGreaterEqual(blok.datum, date(2026, 9, 14))
            self.assertLessEqual(blok.datum, date(2026, 9, 20))
            self.assertLess(blok.datum.weekday(), 5)

    def test_testaccounts_kunnen_niet_inloggen(self):
        self.client.force_login(self.eigenaar)
        self.client.post(reverse("testgegevens"), {"week": "2026-09-16"})
        for nep in Medewerker.objects.filter(username__startswith="demo-"):
            self.assertFalse(nep.has_usable_password())

    def test_twee_keer_draaien_verdubbelt_de_uren_niet(self):
        self.client.force_login(self.eigenaar)
        self.client.post(reverse("testgegevens"), {"week": "2026-09-16"})
        eerste = Uurblok.objects.count()
        self.client.post(reverse("testgegevens"), {"week": "2026-09-16"})
        self.assertEqual(Uurblok.objects.count(), eerste)

    def test_opruimen_haalt_alles_weg_maar_laat_de_rest_staan(self):
        self.client.force_login(self.eigenaar)
        self.client.post(reverse("testgegevens"), {"week": "2026-09-16"})
        self.client.post(reverse("testgegevens"), {"actie": "opruimen"})

        self.assertFalse(Medewerker.objects.filter(username__startswith="demo-").exists())
        self.assertFalse(Uurblok.objects.exists())
        # de echte accounts blijven
        self.assertTrue(Medewerker.objects.filter(username="maarten").exists())
        self.assertTrue(Medewerker.objects.filter(username="sam").exists())

    def test_geen_broncommentaar_op_het_scherm(self):
        # Een {# #}-commentaar over meerdere regels is geen commentaar en
        # belandt zichtbaar op de pagina.
        self.client.force_login(self.sam)
        html = self.client.get(
            reverse("loonstrook"),
            headers={"user-agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) Safari/604.1"},
        ).content.decode()
        self.assertNotIn("{#", html)
        self.assertNotIn("automatische doorverwijzing", html)

    def test_weekoverzicht_staat_vooraan_voor_de_eigenaar(self):
        self.client.force_login(self.eigenaar)
        titels = [t["titel"] for t in self.client.get(reverse("start")).context["onderdelen"]]
        self.assertEqual(titels[:2], ["Uren schrijven", "Weekoverzicht"])

    def test_medewerker_krijgt_geen_weekoverzicht(self):
        self.client.force_login(self.sam)
        titels = [t["titel"] for t in self.client.get(reverse("start")).context["onderdelen"]]
        self.assertNotIn("Weekoverzicht", titels)

    def test_geen_aanmaakformulier_meer_op_het_startscherm(self):
        self.client.force_login(self.eigenaar)
        html = self.client.get(reverse("start")).content.decode()
        self.assertNotIn("Testgegevens aanmaken", html)

    def test_opruimknop_verschijnt_en_verdwijnt_vanzelf(self):
        self.client.force_login(self.eigenaar)
        self.assertNotIn("Testgegevens verwijderen", self.client.get(reverse("start")).content.decode())

        self.client.post(reverse("testgegevens"), {"week": "2026-09-16"})
        self.assertIn("Testgegevens verwijderen", self.client.get(reverse("start")).content.decode())

        self.client.post(reverse("testgegevens"), {"actie": "opruimen"})
        self.assertNotIn("Testgegevens verwijderen", self.client.get(reverse("start")).content.decode())


class MijnProfielTest(TestCase):
    """Je eigen gegevens bekijken en wijzigen, zonder het scherm te verlaten."""

    def setUp(self):
        self.sam = Medewerker.objects.create_user(
            "sam", password="tuinbaas2026", first_name="Sam", last_name="de Wit",
            functie="Hovenier", rol=Medewerker.Rol.MEDEWERKER,
        )
        self.client.force_login(self.sam)

    def test_toont_je_eigen_gegevens_op_slot(self):
        self.sam.telefoon = "0612345678"
        self.sam.save()
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn("Sam de Wit", html)
        self.assertIn("0612345678", html)
        # dezelfde velden, maar niet bewerkbaar tot je op de knop klikt
        self.assertIn("disabled", html)
        self.assertIn("Gegevens wijzigen", html)

    def test_zonder_javascript_openen_de_velden_via_de_link(self):
        html = self.client.get(reverse("mijn_profiel") + "?bewerken=1").content.decode()
        self.assertIn('name="telefoon"', html)
        self.assertNotIn('name="telefoon" disabled', html)
        self.assertIn("Opslaan", html)

    def test_meer_lijst_staat_er_niet_meer(self):
        # die onderdelen staan op het startscherm
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertNotIn("profiellijst", html)

    def test_wijzigen_blijft_op_hetzelfde_adres(self):
        antwoord = self.client.post(
            reverse("mijn_profiel"),
            {"first_name": "Sam", "last_name": "de Wit", "telefoon": "0687654321",
             "kleur": "#5B8FA8", "rijbewijzen": ["BE", "B"],
             "versie": versie_van(self.client, reverse("mijn_profiel"))},
        )
        self.assertEqual(antwoord.status_code, 302)
        self.assertEqual(antwoord.headers["Location"], reverse("mijn_profiel"))
        self.sam.refresh_from_db()
        self.assertEqual(self.sam.telefoon, "0687654321")
        # in de volgorde van het rijbewijs, niet in die van het aanvinken
        self.assertEqual(self.sam.rijbewijzen, ["B", "BE"])

    def test_je_kunt_jezelf_geen_andere_rol_geven(self):
        self.client.post(
            reverse("mijn_profiel"),
            {"first_name": "Sam", "kleur": "#5B8FA8",
             "rol": Medewerker.Rol.EIGENAAR, "username": "baas", "functie": "Directeur"},
        )
        self.sam.refresh_from_db()
        self.assertEqual(self.sam.rol, Medewerker.Rol.MEDEWERKER)
        self.assertEqual(self.sam.username, "sam")
        self.assertEqual(self.sam.functie, "Hovenier")

    def test_eigen_wachtwoord_wijzigen(self):
        antwoord = self.client.post(
            reverse("mijn_profiel"),
            {"actie": "wachtwoord", "huidig": "tuinbaas2026", "nieuw": "nieuwezomer26"},
        )
        self.assertEqual(antwoord.status_code, 302)
        self.sam.refresh_from_db()
        self.assertTrue(self.sam.check_password("nieuwezomer26"))
        # je blijft ingelogd na het wijzigen
        self.assertEqual(self.client.get(reverse("mijn_profiel")).status_code, 200)

    def test_verkeerd_huidig_wachtwoord_wijzigt_niets(self):
        antwoord = self.client.post(
            reverse("mijn_profiel"),
            {"actie": "wachtwoord", "huidig": "fout", "nieuw": "nieuwezomer26"},
        )
        self.assertContains(antwoord, "niet je huidige wachtwoord")
        self.sam.refresh_from_db()
        self.assertTrue(self.sam.check_password("tuinbaas2026"))

    def test_te_zwak_nieuw_wachtwoord_wordt_geweigerd(self):
        self.client.post(
            reverse("mijn_profiel"),
            {"actie": "wachtwoord", "huidig": "tuinbaas2026", "nieuw": "1234"},
        )
        self.sam.refresh_from_db()
        self.assertTrue(self.sam.check_password("tuinbaas2026"))

    def test_bewerkstand_is_zichtbaar_aan_het_formulier(self):
        op_slot = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertNotIn('class="bewerkt"', op_slot)

        open_ = self.client.get(reverse("mijn_profiel") + "?bewerken=1").content.decode()
        self.assertIn('class="bewerkt"', open_)


class ProfielfotoTest(TestCase):
    """Een pasfoto uploaden, verkleind opslaan en overal tonen."""

    @staticmethod
    def _foto(breedte=1600, hoogte=1200, naam="pasfoto.jpg"):
        from io import BytesIO

        from django.core.files.uploadedfile import SimpleUploadedFile
        from PIL import Image

        buffer = BytesIO()
        Image.new("RGB", (breedte, hoogte), (90, 140, 70)).save(buffer, format="JPEG")
        return SimpleUploadedFile(naam, buffer.getvalue(), content_type="image/jpeg")

    def setUp(self):
        self.sam = Medewerker.objects.create_user(
            "sam", password="tuinbaas2026", first_name="Sam", last_name="de Wit"
        )
        self.client.force_login(self.sam)

    def _formuliervelden(self, **extra):
        velden = {"first_name": "Sam", "last_name": "de Wit", "kleur": "#5B8FA8",
                  "versie": versie_van(self.client, reverse("mijn_profiel"))}
        velden.update(extra)
        return velden

    def test_uploaden_slaat_een_verkleinde_versie_op(self):
        from PIL import Image

        self.client.post(
            reverse("mijn_profiel"), self._formuliervelden(profielfoto=self._foto())
        )
        self.sam.refresh_from_db()
        self.assertTrue(self.sam.profielfoto)

        with Image.open(self.sam.profielfoto) as opgeslagen:
            # THUMB_ZIJDE is 400: het origineel van 1600px wordt niet bewaard
            self.assertLessEqual(max(opgeslagen.size), 400)

    def test_een_bestand_dat_geen_foto_is_wordt_geweigerd(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        nep = SimpleUploadedFile("cv.pdf", b"%PDF-1.4 geen foto", content_type="application/pdf")
        self.client.post(reverse("mijn_profiel"), self._formuliervelden(profielfoto=nep))
        self.sam.refresh_from_db()
        self.assertFalse(self.sam.profielfoto)

    def test_opslaan_zonder_nieuwe_foto_laat_de_bestaande_staan(self):
        self.client.post(
            reverse("mijn_profiel"), self._formuliervelden(profielfoto=self._foto())
        )
        self.sam.refresh_from_db()
        eerste = self.sam.profielfoto.name

        self.client.post(reverse("mijn_profiel"), self._formuliervelden(telefoon="0612345678"))
        self.sam.refresh_from_db()
        self.assertEqual(self.sam.profielfoto.name, eerste)
        self.assertEqual(self.sam.telefoon, "0612345678")

    def test_zonder_foto_blijven_de_initialen_staan(self):
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn("SD", html)
        # let op: het woord bolfoto staat ook in het script dat een gekozen
        # foto alvast toont, dus zoeken op de <img> zelf
        self.assertNotIn('<img class="bolfoto"', html)

    def test_met_foto_verschijnt_die_op_het_profiel(self):
        self.client.post(
            reverse("mijn_profiel"), self._formuliervelden(profielfoto=self._foto())
        )
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn('<img class="bolfoto"', html)

    def test_de_foto_staat_ook_op_het_planbord_en_bij_de_aanwezigheid(self):
        self.client.post(
            reverse("mijn_profiel"), self._formuliervelden(profielfoto=self._foto())
        )
        baas = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        self.client.force_login(baas)
        for adres in ("/planbord/", "/aanwezigheid/"):
            self.assertIn('<img class="bolfoto"', self.client.get(adres).content.decode(), adres)
        self.assertContains(self.client.get(reverse("team")), "profielfotos/")

    def test_geen_bestandsknop_tussen_de_gegevens(self):
        # De foto wissel je via het pennetje op de foto, niet via een
        # "Bestand kiezen"-knop in de lijst met gegevens.
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn("fotowissel", html)
        self.assertIn("buiten-beeld", html)
        # het veld zit wél in het formulier
        self.assertIn('name="profielfoto"', html)

    def test_foto_is_niet_te_wijzigen_zolang_je_niet_aan_het_wijzigen_bent(self):
        # Op slot: een tik op de foto mag de fotokiezer niet openen.
        op_slot = self.client.get(reverse("mijn_profiel")).context["formulier"]
        self.assertTrue(op_slot.fields["profielfoto"].widget.attrs.get("disabled"))

        bewerken = self.client.get(reverse("mijn_profiel") + "?bewerken=1").context["formulier"]
        self.assertFalse(bewerken.fields["profielfoto"].widget.attrs.get("disabled"))

    def test_het_fotoveld_staat_niet_in_de_veldgroepen(self):
        velden = [
            veld.name
            for _kop, groep in self.client.get(reverse("mijn_profiel")).context["formulier"].groepen()
            for veld in groep
        ]
        self.assertNotIn("profielfoto", velden)

    def test_pennetje_staat_er_pas_in_de_bewerkstand(self):
        op_slot = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn('class="fotowissel"', op_slot)

        bewerken = self.client.get(reverse("mijn_profiel") + "?bewerken=1").content.decode()
        self.assertIn('class="fotowissel aan"', bewerken)


class WisselenTest(TestCase):
    """Als eigenaar meekijken in het account van een medewerker."""

    def setUp(self):
        self.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR,
            mag_meekijken=True,
        )
        self.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    def ingelogd(self):
        return self.client.get(reverse("start")).context["user"]

    def test_eigenaar_ziet_de_knoppen_medewerker_niet(self):
        self.client.force_login(self.maarten)
        html = self.client.get(reverse("start")).content.decode()
        self.assertIn(reverse("wissel_naar", args=[self.sam.pk]), html)

        self.client.force_login(self.sam)
        html = self.client.get(reverse("start")).content.decode()
        self.assertNotIn("Bekijk als medewerker", html)

    def test_wisselen_en_terug(self):
        self.client.force_login(self.maarten)
        self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        self.assertEqual(self.ingelogd(), self.sam)
        html = self.client.get(reverse("start")).content.decode()
        self.assertIn("Terug naar Maarten", html)

        self.client.post(reverse("wissel_terug"))
        self.assertEqual(self.ingelogd(), self.maarten)
        html = self.client.get(reverse("start")).content.decode()
        self.assertNotIn('class="meekijkbalk"', html)

    def test_medewerker_kan_niet_wisselen(self):
        self.client.force_login(self.sam)
        antwoord = self.client.post(reverse("wissel_naar", args=[self.maarten.pk]))
        self.assertEqual(antwoord.status_code, 404)
        self.assertEqual(self.ingelogd(), self.sam)

    def test_niet_naar_een_andere_eigenaar_of_iemand_uit_dienst(self):
        tweede = Medewerker.objects.create_user("els", password="x", rol=Medewerker.Rol.EIGENAAR)
        weg = Medewerker.objects.create_user(
            "piet", password="x", is_active=False, uit_dienst_sinds=date(2026, 1, 1)
        )
        self.client.force_login(self.maarten)
        for persoon in (tweede, weg):
            antwoord = self.client.post(reverse("wissel_naar", args=[persoon.pk]))
            self.assertEqual(antwoord.status_code, 404)
        self.assertEqual(self.ingelogd(), self.maarten)

    def test_alleen_met_post(self):
        self.client.force_login(self.maarten)
        antwoord = self.client.get(reverse("wissel_naar", args=[self.sam.pk]))
        self.assertEqual(antwoord.status_code, 405)
        self.assertEqual(self.ingelogd(), self.maarten)

    def test_terug_zonder_te_hebben_gewisseld_doet_niets(self):
        # Een medewerker die zelf "terug" post, wordt niet ineens eigenaar.
        self.client.force_login(self.sam)
        self.client.post(reverse("wissel_terug"))
        self.assertEqual(self.ingelogd(), self.sam)

    def test_testaccounts_zonder_wachtwoord_zijn_ook_te_bekijken(self):
        # Juist die hebben uren, dus daar wil je in kunnen kijken.
        self.client.force_login(self.maarten)
        self.client.post(reverse("testgegevens"), {"week": "2026-09-16"})
        nep = Medewerker.objects.filter(username__startswith="demo-").first()
        self.client.post(reverse("wissel_naar", args=[nep.pk]))
        self.assertEqual(self.ingelogd(), nep)


class PersoonskaartTest(TestCase):
    """De gegevens van één medewerker als venster op het weekoverzicht."""

    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.sam = Medewerker.objects.create_user(
            "sam", password="x", first_name="Sam", last_name="de Wit",
            telefoon="06 12345678", noodcontact_naam="Anne", noodcontact_relatie="partner",
            noodcontact_telefoon="06 87654321", rijbewijzen=["B", "BE"],
        )

    def test_eigenaar_ziet_de_gegevens(self):
        self.client.force_login(self.maarten)
        html = self.client.get(reverse("medewerker_kaart", args=[self.sam.pk])).content.decode()
        self.assertIn("Sam de Wit", html)
        self.assertIn('href="tel:06 12345678"', html)
        self.assertIn("Anne (partner)", html)
        self.assertIn("B, BE", html)
        self.assertIn(reverse("medewerker_bewerken", args=[self.sam.pk]), html)

    def test_medewerker_niet(self):
        self.client.force_login(self.sam)
        antwoord = self.client.get(reverse("medewerker_kaart", args=[self.maarten.pk]))
        self.assertEqual(antwoord.status_code, 404)

    def test_naam_op_het_weekoverzicht_opent_de_kaart(self):
        self.client.force_login(self.maarten)
        html = self.client.get(reverse("planbord")).content.decode()
        self.assertIn(f'data-paneel-url="{reverse("medewerker_kaart", args=[self.sam.pk])}"', html)
        self.assertIn('id="persoon-detail"', html)


class MedewerkerZoalsProfielTest(TestCase):
    """Het medewerkersscherm werkt als Mijn profiel (medewerkers/_gegevens.html)."""

    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam", telefoon="0612")

    def setUp(self):
        self.client.force_login(self.maarten)
        self.adres = reverse("medewerker_bewerken", args=[self.sam.pk])

    def test_eerst_op_slot(self):
        html = self.client.get(self.adres).content.decode()
        self.assertIn('id="wijzig-knop"', html)
        self.assertRegex(html, r'<input[^>]*name="telefoon"[^>]*disabled')
        self.assertRegex(html, r'id="opslaanrij" hidden')
        # geen "Bestand kiezen" in beeld: de foto zit achter het pennetje,
        # en staat er dus maar één keer (niet ook nog tussen de velden)
        self.assertIn('class="buiten-beeld"', html)
        self.assertEqual(html.count('name="profielfoto"'), 1)

    def test_bewerken_zet_de_velden_open(self):
        html = self.client.get(self.adres + "?bewerken=1").content.decode()
        self.assertNotRegex(html, r'<input[^>]*name="telefoon"[^>]*disabled')
        self.assertIn('class="bewerkt"', html)

    def test_opslaan_blijft_op_dezelfde_pagina(self):
        gegevens = {
            "first_name": "Sam", "last_name": "de Wit", "username": "sam",
            "rol": Medewerker.Rol.MEDEWERKER, "telefoon": "06 99", "kleur": "#5B8FA8",
            "vaste_werkdagen": [0, 1, 2, 3, 4],
            "versie": versie_van(self.client, self.adres),
        }
        antwoord = self.client.post(self.adres, gegevens)
        self.assertRedirects(antwoord, self.adres)
        self.sam.refresh_from_db()
        self.assertEqual(self.sam.telefoon, "06 99")

    def test_fout_houdt_het_formulier_open(self):
        antwoord = self.client.post(self.adres, {"first_name": "", "username": "sam", "rol": "medewerker"})
        html = antwoord.content.decode()
        self.assertIn('class="bewerkt"', html)
        self.assertNotRegex(html, r'id="opslaanrij" hidden')

    def test_nieuwe_medewerker_meteen_open(self):
        html = self.client.get(reverse("medewerker_nieuw")).content.decode()
        self.assertIn('class="bewerkt"', html)
        self.assertIn("Medewerker toevoegen", html)
        self.assertIn("leeg-bol", html)


class KlikbareGegevensTest(TestCase):
    """Telefoon en e-mail zijn in de leesstand een link (_gegevens.html)."""

    def test_tel_en_mailto_op_profiel_en_medewerkersscherm(self):
        maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR,
            telefoon="06 11", email="m@voorbeeld.nl",
        )
        sam = Medewerker.objects.create_user(
            "sam", password="x", first_name="Sam", telefoon="06 22", noodcontact_telefoon="06 33"
        )
        self.client.force_login(maarten)
        for adres, verwacht in (
            (reverse("mijn_profiel"), ['href="tel:06 11"', 'href="mailto:m@voorbeeld.nl"']),
            (reverse("medewerker_bewerken", args=[sam.pk]), ['href="tel:06 22"', 'href="tel:06 33"']),
        ):
            html = self.client.get(adres).content.decode()
            for stuk in verwacht:
                self.assertIn(stuk, html, adres)
        # een leeg veld wordt geen link
        html = self.client.get(reverse("medewerker_bewerken", args=[sam.pk])).content.decode()
        self.assertNotIn('href="mailto:', html)


class LeegDatumveldTest(TestCase):
    """Een lege datum op slot toont een streepje, geen dd/mm/jjjj."""

    def test_leeg_en_gevuld(self):
        maarten = Medewerker.objects.create_user("maarten", password="x", rol=Medewerker.Rol.EIGENAAR)
        leeg = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        gevuld = Medewerker.objects.create_user(
            "joep", password="x", first_name="Joep", in_dienst_sinds=date(2022, 4, 1)
        )
        self.client.force_login(maarten)
        html = self.client.get(reverse("medewerker_bewerken", args=[leeg.pk])).content.decode()
        self.assertRegex(html, r'<input type="text" name="in_dienst_sinds"[^>]*data-type="date"[^>]*placeholder="—"|<input type="text" name="in_dienst_sinds"[^>]*placeholder="—"[^>]*data-type="date"')
        html = self.client.get(reverse("medewerker_bewerken", args=[gevuld.pk])).content.decode()
        self.assertRegex(html, r'<input type="date" name="in_dienst_sinds" value="2022-04-01"')
        # in de bewerkstand gewoon een datumveld
        html = self.client.get(reverse("medewerker_bewerken", args=[leeg.pk]) + "?bewerken=1").content.decode()
        self.assertRegex(html, r'<input type="date" name="in_dienst_sinds"')



class RijbewijzenEnKleurTest(TestCase):
    """Rijbewijs als aanvinkbare categorieën, "Kleur" zonder eigen kopje en
    geen uitleg meer onder "Relatie" (29-09-2026)."""

    @classmethod
    def setUpTestData(cls):
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    def setUp(self):
        self.client.force_login(self.sam)

    def test_alle_categorieen_aan_te_vinken(self):
        html = self.client.get(reverse("mijn_profiel") + "?bewerken=1").content.decode()
        for code in ("AM", "A1", "A2", "A", "B", "BE", "C1", "C1E", "C", "CE", "D1", "D1E", "D", "DE", "T"):
            self.assertIn(f'value="{code}"', html, code)
        self.assertEqual(html.count('name="rijbewijzen"'), 15)
        for groep in ("Bromfiets en motor", "Auto", "Vrachtwagen", "Bus", "Trekker"):
            self.assertIn(groep, html)

    def test_kleurvlak_toont_de_kleur_van_je_rondje(self):
        # Nog nooit een kleur gekozen: het vlakje toont de uitgerekende kleur
        # van je rondje, niet een vaste blauwe.
        from uren.kalender import medewerker_kleur_van
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn(f'name="kleur" value="{medewerker_kleur_van(self.sam)}"', html)

    def test_onbekende_categorie_wordt_geweigerd(self):
        self.client.post(reverse("mijn_profiel"), {"first_name": "Sam", "kleur": "#5B8FA8", "rijbewijzen": ["X"]})
        self.sam.refresh_from_db()
        self.assertEqual(self.sam.rijbewijzen, [])

    def test_geen_in_de_app_en_geen_relatie_uitleg(self):
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertNotIn("In de app", html)
        self.assertNotIn("Bijvoorbeeld partner", html)
        self.assertIn(">Kleur</label>", html)

    def test_migratie_zet_de_oude_velden_over(self):
        import importlib
        from types import SimpleNamespace
        overzetten = importlib.import_module("medewerkers.migrations.0005_rijbewijzen").overzetten
        opgeslagen = []

        class Nep(SimpleNamespace):
            def save(self, update_fields):
                opgeslagen.append((self.username, self.rijbewijzen))

        mensen = [Nep(username="piet", rijbewijs="B", aanhanger=False),
                  Nep(username="kees", rijbewijs="C", aanhanger=True),
                  Nep(username="jan", rijbewijs="", aanhanger=False)]
        apps = SimpleNamespace(get_model=lambda *a: SimpleNamespace(objects=SimpleNamespace(all=lambda: mensen)))
        overzetten(apps, None)
        self.assertEqual(opgeslagen, [("piet", ["B"]), ("kees", ["B", "BE", "C"])])


class OpslaanRechtsbovenTest(TestCase):
    """Tijdens het wijzigen staan Opslaan en Annuleren ook rechtsboven."""

    def test_alleen_in_de_bewerkstand_en_aan_het_formulier_gekoppeld(self):
        sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        self.client.force_login(sam)
        html = self.client.get(reverse("mijn_profiel")).content.decode()
        self.assertIn('id="bewerkacties" hidden', html)
        html = self.client.get(reverse("mijn_profiel") + "?bewerken=1").content.decode()
        self.assertNotIn('id="bewerkacties" hidden', html)
        self.assertIn('<button type="submit" form="gegevensformulier"', html)
        # en de knop rechtsboven slaat echt op
        antwoord = self.client.post(reverse("mijn_profiel"), {"first_name": "Samuel", "kleur": "#5B8FA8",
                                                              "versie": versie_van(self.client, reverse("mijn_profiel"))})
        self.assertRedirects(antwoord, reverse("mijn_profiel"))


class WachtwoordVergetenTest(TestCase):
    """"Wachtwoord vergeten" op de inlogpagina (config/urls.py)."""

    @classmethod
    def setUpTestData(cls):
        cls.sam = Medewerker.objects.create_user(
            "sam", password="oudwachtwoord26", first_name="Sam", email="sam@voorbeeld.nl"
        )

    def aanvragen(self, adres):
        return self.client.post(reverse("wachtwoord_vergeten"), {"email": adres})

    def link_uit_mail(self):
        from django.core import mail
        return re.search(r"https?://[^/\s]+(/wachtwoord-herstellen/\S+/)", mail.outbox[-1].body).group(1)

    def test_inlogpagina_heeft_de_link(self):
        html = self.client.get(reverse("inloggen")).content.decode()
        self.assertIn(f'href="{reverse("wachtwoord_vergeten")}"', html)

    def test_mail_met_link_en_gebruikersnaam_naar_het_profieladres(self):
        from django.core import mail
        antwoord = self.aanvragen("sam@voorbeeld.nl")
        self.assertRedirects(antwoord, reverse("wachtwoord_verstuurd"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["sam@voorbeeld.nl"])
        self.assertIn("Je gebruikersnaam is: sam", mail.outbox[0].body)
        self.assertIn("/wachtwoord-herstellen/", mail.outbox[0].body)
        self.assertNotIn("\n", mail.outbox[0].subject)

    def test_nieuw_wachtwoord_zetten_en_inloggen(self):
        self.aanvragen("sam@voorbeeld.nl")
        link = self.link_uit_mail()
        # Django stuurt eerst door naar een adres zonder token in de url
        antwoord = self.client.get(link, follow=True)
        self.assertContains(antwoord, "Nieuw wachtwoord")
        formulieradres = antwoord.redirect_chain[-1][0]
        antwoord = self.client.post(
            formulieradres, {"new_password1": "zomertuin2026", "new_password2": "zomertuin2026"}
        )
        self.assertRedirects(antwoord, reverse("wachtwoord_klaar"))
        self.assertTrue(self.client.login(username="sam", password="zomertuin2026"))
        self.assertFalse(self.client.login(username="sam", password="oudwachtwoord26"))

    def test_link_werkt_maar_een_keer(self):
        self.aanvragen("sam@voorbeeld.nl")
        link = self.link_uit_mail()
        formulieradres = self.client.get(link, follow=True).redirect_chain[-1][0]
        self.client.post(formulieradres, {"new_password1": "zomertuin2026", "new_password2": "zomertuin2026"})
        self.client.logout()
        antwoord = self.client.get(link, follow=True)
        self.assertContains(antwoord, "Deze link werkt niet meer")

    def test_te_zwak_wachtwoord_wordt_geweigerd(self):
        self.aanvragen("sam@voorbeeld.nl")
        formulieradres = self.client.get(self.link_uit_mail(), follow=True).redirect_chain[-1][0]
        antwoord = self.client.post(formulieradres, {"new_password1": "1234", "new_password2": "1234"})
        self.assertEqual(antwoord.status_code, 200)
        self.sam.refresh_from_db()
        self.assertTrue(self.sam.check_password("oudwachtwoord26"))
        self.assertContains(antwoord, "Minstens 8 tekens")

    def test_onbekend_adres_zelfde_pagina_geen_mail(self):
        from django.core import mail
        antwoord = self.aanvragen("niemand@voorbeeld.nl")
        self.assertRedirects(antwoord, reverse("wachtwoord_verstuurd"))
        self.assertEqual(len(mail.outbox), 0)

    def test_uit_dienst_krijgt_geen_mail(self):
        from django.core import mail
        self.sam.is_active = False
        self.sam.save()
        self.aanvragen("sam@voorbeeld.nl")
        self.assertEqual(len(mail.outbox), 0)


@override_settings(TESTFUNCTIES=False)
class ZonderTestfunctiesTest(TestCase):
    """Maartens echte omgeving (degroenem.handigerai.nl): geen meekijken als
    medewerker en geen /beheer/ voor een eigenaar."""

    def setUp(self):
        self.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )
        self.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    def test_geen_wisselknoppen_en_zonder_recht_geen_meekijken(self):
        self.client.force_login(self.maarten)
        html = self.client.get(reverse("start")).content.decode()
        self.assertNotIn(reverse("wissel_naar", args=[self.sam.pk]), html)
        antwoord = self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        self.assertEqual(antwoord.status_code, 404)
        self.assertEqual(self.client.get(reverse("start")).context["user"], self.maarten)

    def test_met_recht_wel_meekijken_via_de_medewerkerpagina(self):
        Medewerker.objects.filter(pk=self.maarten.pk).update(mag_meekijken=True)
        self.client.force_login(self.maarten)
        self.assertNotIn(reverse("wissel_naar", args=[self.sam.pk]), self.client.get(reverse("start")).content.decode())
        pagina = self.client.get(reverse("medewerker_bewerken", args=[self.sam.pk]))
        self.assertContains(pagina, reverse("wissel_naar", args=[self.sam.pk]))
        self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        self.assertEqual(self.client.get(reverse("start")).context["user"], self.sam)

    def test_eigenaar_komt_niet_in_beheer(self):
        self.assertFalse(self.maarten.is_staff)
        self.client.force_login(self.maarten)
        self.assertNotEqual(self.client.get("/beheer/").status_code, 200)


class MaakEigenaarTest(TestCase):
    def test_maakt_eigenaar_met_onbekend_wachtwoord_dat_te_resetten_is(self):
        call_command(
            "maak_eigenaar", "maarten", "maarten@voorbeeld.nl", "--voornaam", "Maarten",
            stdout=StringIO(),
        )
        maarten = Medewerker.objects.get(username="maarten")
        self.assertTrue(maarten.is_eigenaar)
        self.assertEqual(maarten.backup_email, "maarten@voorbeeld.nl")
        # Wel een bruikbaar wachtwoord, anders stuurt Django geen resetmail.
        self.assertTrue(maarten.has_usable_password())
        self.client.post(reverse("wachtwoord_vergeten"), {"email": "maarten@voorbeeld.nl"})
        self.assertEqual(len(mail.outbox), 1)

    def test_bestaand_account_of_fout_adres_weigert(self):
        Medewerker.objects.create_user("maarten", password="x")
        with self.assertRaises(CommandError):
            call_command("maak_eigenaar", "maarten", "maarten@voorbeeld.nl")
        with self.assertRaises(CommandError):
            call_command("maak_eigenaar", "els", "geen-adres")


class VerborgenBeheerderTest(TestCase):
    """Het HandigerAI-account (manage.py maak_beheerder): kan inloggen en
    alles zien, maar staat in geen enkele lijst."""

    def setUp(self):
        self.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR,
            backup_email="maarten@voorbeeld.nl",
        )
        self.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        with patch("medewerkers.management.commands.maak_beheerder.getpass", return_value="Lang-genoeg-wachtwoord-26"):
            call_command("maak_beheerder", "admin", stdout=StringIO())
        self.admin = Medewerker.alle.get(username="admin")

    def test_is_verborgen_eigenaar_en_superuser(self):
        self.assertTrue(self.admin.verborgen)
        self.assertTrue(self.admin.is_eigenaar)
        self.assertTrue(self.admin.is_superuser and self.admin.is_staff)
        self.assertNotIn(self.admin, Medewerker.objects.all())

    def test_kan_inloggen_met_zijn_wachtwoord(self):
        self.assertTrue(
            self.client.login(username="admin", password="Lang-genoeg-wachtwoord-26")
        )
        self.assertEqual(self.client.get(reverse("start")).status_code, 200)

    def test_staat_niet_in_lijsten_of_tellingen(self):
        self.client.force_login(self.maarten)
        for adres in (reverse("team"), reverse("aanwezigheid"), reverse("planbord")):
            html = self.client.get(adres).content.decode()
            self.assertIn("Sam", html, adres)
            self.assertNotIn("HandigerAI", html, adres)
        from uren import backup, bezetting
        self.assertNotIn(self.admin, bezetting.medewerkers_tussen(date(2026, 1, 1), date(2026, 12, 31)))
        self.assertEqual(backup.ontvangers(), ["maarten@voorbeeld.nl"])

    def test_wachtwoord_vergeten_werkt_ook_voor_hem(self):
        self.client.post(reverse("wachtwoord_vergeten"), {"email": "kennismaken@handigerai.nl"})
        self.assertEqual(len(mail.outbox), 1)

    def test_bestaande_naam_of_ongelijke_wachtwoorden_weigert(self):
        with self.assertRaises(CommandError):
            call_command("maak_beheerder", "admin")
        with patch(
            "medewerkers.management.commands.maak_beheerder.getpass", side_effect=["Een-wachtwoord-26", "Ander-wachtwoord-26"]
        ):
            with self.assertRaises(CommandError):
                call_command("maak_beheerder", "beheer")


class FoutpaginasEnLoonstrookTest(TestCase):
    """Eigen foutpagina's in plaats van Django's Engelse, en de loonstrook in
    een nieuw tabblad (03-10-2026)."""

    @override_settings(DEBUG=False)
    def test_404_in_de_stijl_van_de_app(self):
        sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        self.client.force_login(sam)
        antwoord = self.client.get("/bestaat-niet/")
        self.assertEqual(antwoord.status_code, 404)
        self.assertContains(antwoord, "Deze pagina bestaat niet (meer)", status_code=404)
        self.assertContains(antwoord, "Naar de start", status_code=404)
        # ook een medewerker op een scherm van de eigenaar krijgt deze pagina
        antwoord = self.client.get(reverse("medewerkers"))
        self.assertContains(antwoord, "Deze pagina bestaat niet (meer)", status_code=404)

    def test_500_zonder_context(self):
        from django.test import RequestFactory
        from django.views.defaults import server_error
        antwoord = server_error(RequestFactory().get("/"))
        self.assertEqual(antwoord.status_code, 500)
        self.assertIn("Er ging iets mis", antwoord.content.decode())

    def test_verlopen_formulier(self):
        from django.test import Client
        sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        streng = Client(enforce_csrf_checks=True)
        streng.force_login(sam)
        antwoord = streng.post(reverse("mijn_profiel"), {"first_name": "Sam"})
        self.assertContains(antwoord, "Deze pagina stond te lang open", status_code=403)

    def test_loonstrook_opent_in_een_nieuw_tabblad(self):
        sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        self.client.force_login(sam)
        html = self.client.get(reverse("start")).content.decode()
        self.assertRegex(html, rf'href="{reverse("loonstrook")}"\s*target="_blank" rel="noopener"')


class StresstestMedewerkersTest(TestCase):
    """Stresstest 03-10-2026: B3, B4, B9, B16 en B21."""

    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user("maarten", password="x", first_name="Maarten",
                                                     rol=Medewerker.Rol.EIGENAAR)
        cls.admin = Medewerker.objects.create_user("admin", password="x", first_name="HandigerAI",
                                                   rol=Medewerker.Rol.EIGENAAR)
        Medewerker.alle.filter(pk=cls.admin.pk).update(verborgen=True)
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    @override_settings(TESTFUNCTIES=False)
    def test_testgegevens_staan_uit_op_de_echte_omgeving(self):
        self.client.force_login(self.maarten)
        self.assertEqual(self.client.post(reverse("testgegevens"), {"actie": "aanmaken"}).status_code, 404)
        self.assertEqual(Medewerker.alle.count(), 3)

    def test_verborgen_account_kan_terugwisselen(self):
        Medewerker.alle.filter(pk=self.admin.pk).update(mag_meekijken=True)
        self.client.force_login(Medewerker.alle.get(pk=self.admin.pk))
        self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        self.assertContains(self.client.get(reverse("start")), reverse("wissel_terug"))
        antwoord = self.client.post(reverse("wissel_terug"), follow=True)
        self.assertContains(antwoord, "Je bent weer HandigerAI")

    def test_kleur_moet_een_hexkleur_zijn(self):
        self.client.force_login(self.sam)
        antwoord = self.client.post(reverse("mijn_profiel"), {"first_name": "Sam", "kleur": '"><b>'})
        self.assertContains(antwoord, "Kies een kleur als #RRGGBB")
        self.sam.refresh_from_db()
        self.assertEqual(self.sam.kleur, "")

    def test_te_kort_wachtwoord_geeft_een_nederlandse_melding(self):
        self.client.force_login(self.sam)
        antwoord = self.client.post(reverse("mijn_profiel"),
                                    {"actie": "wachtwoord", "huidig": "x", "nieuw": "kort", "nieuw2": "kort"})
        self.assertContains(antwoord, "Dit wachtwoord is te kort. Kies minstens 8 tekens.")
        self.assertNotContains(antwoord, "too short")

    def test_dubbel_verstuurde_nieuwe_medewerker_geeft_geen_foutpagina(self):
        from django.db import IntegrityError
        self.client.force_login(self.maarten)
        gegevens = {"first_name": "Kees", "username": "kees", "rol": "medewerker", "kleur": "#336699",
                    "vaste_werkdagen": [0], "wachtwoord": "Sterk-wachtwoord-77"}
        # De tweede aanvraag komt binnen terwijl de eerste nog opslaat: het
        # formulier ziet nog geen "kees", de database wel.
        with patch("medewerkers.forms.NieuweMedewerkerForm.save", side_effect=IntegrityError):
            antwoord = self.client.post(reverse("medewerker_nieuw"), gegevens)
        self.assertEqual(antwoord.status_code, 200)
        self.assertContains(antwoord, "Er bestaat al een gebruiker met deze gebruikersnaam")


class HoofdlettersInGebruikersnaamTest(TestCase):
    """Stresstest 03-10-2026, B11."""

    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user("maarten", password="x", first_name="Maarten",
                                                     rol=Medewerker.Rol.EIGENAAR)
        cls.kees = Medewerker.objects.create_user("kees", password="Geheim-wachtwoord-1", first_name="Kees")

    def test_inloggen_met_hoofdletter(self):
        antwoord = self.client.post(reverse("inloggen"), {"username": "Kees", "password": "Geheim-wachtwoord-1"})
        self.assertEqual(antwoord.status_code, 302)
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.kees.pk)

    def test_bij_twee_varianten_wint_de_exacte(self):
        kees_hoofd = Medewerker.objects.create_user("KEES", password="Ander-wachtwoord-2")
        self.client.post(reverse("inloggen"), {"username": "KEES", "password": "Ander-wachtwoord-2"})
        self.assertEqual(int(self.client.session["_auth_user_id"]), kees_hoofd.pk)

    def test_naam_die_alleen_in_hoofdletters_verschilt_mag_niet(self):
        self.client.force_login(self.maarten)
        antwoord = self.client.post(reverse("medewerker_nieuw"), {
            "first_name": "Kees", "username": "KEES", "rol": "medewerker", "kleur": "#336699",
            "wachtwoord": "Sterk-wachtwoord-77",
        })
        self.assertContains(antwoord, "Er bestaat al een gebruiker met deze gebruikersnaam")
        self.assertFalse(Medewerker.alle.filter(username="KEES").exists())

    def test_wachtwoord_mag_niet_op_de_gebruikersnaam_lijken(self):
        self.client.force_login(self.maarten)
        antwoord = self.client.post(reverse("medewerker_nieuw"), {
            "first_name": "Piet", "username": "pietjepuk99", "rol": "medewerker", "kleur": "#336699",
            "wachtwoord": "pietjepuk99",
        })
        self.assertEqual(antwoord.status_code, 200)
        self.assertFalse(Medewerker.alle.filter(username="pietjepuk99").exists())


class RemOpRadenTest(TestCase):
    """Stresstest 03-10-2026, B5: geen rem op inlogpogingen en resetmails."""

    @classmethod
    def setUpTestData(cls):
        cls.kees = Medewerker.objects.create_user("kees", password="Geheim-wachtwoord-1", first_name="Kees",
                                                  email="kees@example.test")

    def test_na_tien_foute_pogingen_even_niet(self):
        from . import rem
        for i in range(rem.MAX_PER_NAAM):
            antwoord = self.client.post(reverse("inloggen"), {"username": "kees", "password": f"fout{i}"})
            self.assertContains(antwoord, "klopt niet")
        # nu ook met het goede wachtwoord niet, en een duidelijke melding
        antwoord = self.client.post(reverse("inloggen"), {"username": "Kees", "password": "Geheim-wachtwoord-1"})
        self.assertContains(antwoord, "Te veel pogingen")
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_gelukt_inloggen_wist_de_teller(self):
        from .models import Poging
        for i in range(3):
            self.client.post(reverse("inloggen"), {"username": "kees", "password": f"fout{i}"})
        self.client.post(reverse("inloggen"), {"username": "kees", "password": "Geheim-wachtwoord-1"})
        self.assertFalse(Poging.objects.filter(sleutel="kees").exists())

    def test_resetmails_per_adres_beperkt(self):
        from . import rem
        for _ in range(rem.MAX_RESET_PER_ADRES + 3):
            antwoord = self.client.post(reverse("wachtwoord_vergeten"), {"email": "kees@example.test"})
            self.assertEqual(antwoord.status_code, 302)
        self.assertEqual(len(mail.outbox), rem.MAX_RESET_PER_ADRES)


class StartschermTijdzoneTest(TestCase):
    """De urenwidget op het startscherm rekende met de serverklok (UTC): zondag
    op maandag tussen 00:00 en 02:00 stond "deze week" nog op de vorige."""

    def test_maandag_half_een_is_al_de_nieuwe_week(self):
        from datetime import datetime, timezone as dt_timezone
        from unittest.mock import patch
        sam = Medewerker.objects.create_user("sam", password="x")
        self.client.force_login(sam)
        # 22:30 UTC op zondag = 00:30 maandag 7 september in Amsterdam
        with patch("django.utils.timezone.now", return_value=datetime(2026, 9, 6, 22, 30, tzinfo=dt_timezone.utc)):
            antwoord = self.client.get(reverse("start"))
        self.assertEqual(antwoord.context["vandaag"], date(2026, 9, 7))


class MedewerkerVerwijderenTest(TestCase):
    """Definitief weghalen vanuit uit dienst (05-10-2026): uren en
    aanwezigheid weg, foto's en documenten blijven."""

    def setUp(self):
        from klussen.models import Bijlage, Klus
        from uren.models import Aanwezigheid, Uurblok
        self.eigenaar = Medewerker.objects.create_user("maarten", password="x", first_name="Maarten",
                                                       rol=Medewerker.Rol.EIGENAAR)
        self.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam",
                                                  uit_dienst_sinds=date(2026, 10, 1), is_active=False)
        klus = Klus.objects.create(naam="Tuin")
        blok = Uurblok.objects.create(medewerker=self.sam, klus=klus, datum=date(2026, 9, 7),
                                      begintijd=time(8), eindtijd=time(10))
        Aanwezigheid.objects.create(medewerker=self.sam, datum=date(2026, 9, 8), aanwezig=False, reden="ziek")
        self.foto = Bijlage.objects.create(soort=Bijlage.Soort.FOTO, bestand="bijlagen/x.jpg", klus=klus,
                                           uurblok=blok, toegevoegd_door=self.sam)
        self.prive = Bijlage.objects.create(soort=Bijlage.Soort.DOCUMENT, bestand="bijlagen/y.pdf", klus=klus)
        self.prive.zichtbaar_voor.add(self.sam)
        self.client.force_login(self.eigenaar)

    def test_uren_weg_fotos_blijven(self):
        from uren.models import Aanwezigheid, Uurblok
        antwoord = self.client.post(reverse("medewerker_verwijderen", args=[self.sam.pk]), follow=True)
        self.assertContains(antwoord, "Sam is verwijderd, met 1 uurblok.")
        self.assertFalse(Medewerker.alle.filter(pk=self.sam.pk).exists())
        self.assertFalse(Uurblok.objects.exists())
        self.assertFalse(Aanwezigheid.objects.exists())
        self.foto.refresh_from_db()
        self.assertEqual((self.foto.uurblok, self.foto.toegevoegd_door), (None, None))

    def test_document_alleen_voor_hem_blijft_afgeschermd(self):
        self.client.post(reverse("medewerker_verwijderen", args=[self.sam.pk]))
        self.assertEqual(list(self.prive.zichtbaar_voor.all()), [self.eigenaar])

    def test_alleen_wie_uit_dienst_is(self):
        Medewerker.objects.filter(pk=self.sam.pk).update(uit_dienst_sinds=None, is_active=True)
        self.client.post(reverse("medewerker_verwijderen", args=[self.sam.pk]))
        self.assertTrue(Medewerker.objects.filter(pk=self.sam.pk).exists())

    def test_jezelf_niet_en_alleen_met_post(self):
        Medewerker.objects.filter(pk=self.eigenaar.pk).update(uit_dienst_sinds=date(2026, 10, 1))
        self.client.post(reverse("medewerker_verwijderen", args=[self.eigenaar.pk]))
        self.assertTrue(Medewerker.objects.filter(pk=self.eigenaar.pk).exists())
        self.assertEqual(self.client.get(reverse("medewerker_verwijderen", args=[self.sam.pk])).status_code, 405)
        self.assertTrue(Medewerker.objects.filter(pk=self.sam.pk).exists())

    def test_medewerker_mag_niet(self):
        kees = Medewerker.objects.create_user("kees", password="x")
        self.client.force_login(kees)
        self.assertEqual(self.client.post(reverse("medewerker_verwijderen", args=[self.sam.pk])).status_code, 404)
        self.assertTrue(Medewerker.alle.filter(pk=self.sam.pk).exists())

    def test_verwijderknop_alleen_bij_uit_dienst(self):
        verwijderen = reverse("medewerker_verwijderen", args=[self.sam.pk])
        self.assertContains(self.client.get(reverse("medewerker_bewerken", args=[self.sam.pk])), verwijderen)
        Medewerker.objects.filter(pk=self.sam.pk).update(uit_dienst_sinds=None, is_active=True)
        self.assertNotContains(self.client.get(reverse("medewerker_bewerken", args=[self.sam.pk])), verwijderen)
        eigen = reverse("medewerker_bewerken", args=[self.eigenaar.pk])
        self.assertNotContains(self.client.get(eigen), reverse("medewerker_verwijderen", args=[self.eigenaar.pk]))


class AppOpBeginschermTest(TestCase):
    """De klusapp als PWA (config/pwa.py): manifest, service worker en
    offline-pagina moeten zonder inloggen bereikbaar zijn, en de offline-
    pagina mag nooit gegevens van wie ingelogd is bevatten — hij staat in de
    cache van de telefoon."""

    @classmethod
    def setUpTestData(cls):
        cls.medewerker = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )

    def test_manifest_zonder_inloggen(self):
        antwoord = self.client.get("/manifest.webmanifest")
        self.assertEqual(antwoord.status_code, 200)
        self.assertEqual(antwoord["Content-Type"], "application/manifest+json")
        manifest = antwoord.json()
        self.assertEqual(manifest["display"], "standalone")
        self.assertEqual(manifest["start_url"], "/")
        self.assertEqual(manifest["name"], "De Groene M")
        self.assertEqual(manifest["short_name"], "De Groene M")
        maten = {(i["sizes"], i.get("purpose", "any")) for i in manifest["icons"]}
        self.assertIn(("192x192", "any"), maten)
        self.assertIn(("512x512", "any"), maten)
        self.assertIn(("512x512", "maskable"), maten)

    def test_service_worker_in_de_root(self):
        antwoord = self.client.get("/sw.js")
        self.assertEqual(antwoord.status_code, 200)
        self.assertTrue(antwoord["Content-Type"].startswith("text/javascript"))
        self.assertEqual(antwoord["Service-Worker-Allowed"], "/")
        self.assertIn("no-cache", antwoord["Cache-Control"])
        js = antwoord.content.decode()
        self.assertIn('"/static/css/app.css"', js)
        self.assertIn('"/offline/"', js)
        self.assertNotIn("&quot;", js)

    def test_offline_zonder_navigatie_of_naam(self):
        self.client.force_login(self.medewerker)
        antwoord = self.client.get(reverse("offline"))
        self.assertEqual(antwoord.status_code, 200)
        html = antwoord.content.decode()
        self.assertIn("Geen verbinding", html)
        self.assertNotIn('class="sidebar', html)
        self.assertNotIn("Sam", html)

    def test_basis_verwijst_naar_manifest(self):
        html = self.client.get(reverse("inloggen")).content.decode()
        self.assertIn('rel="manifest" href="/manifest.webmanifest"', html)
        self.assertIn("app-installeren.js", html)

    @override_settings(INSTALLEERBALK=True)
    def test_installeerbalkje_alleen_op_startscherm(self):
        self.client.force_login(self.medewerker)
        self.assertIn('id="installeer"', self.client.get(reverse("start")).content.decode())
        self.assertNotIn('id="installeer"', self.client.get(reverse("klussen")).content.decode())

    def test_installeerbalkje_staat_standaard_uit(self):
        # Thijmen, 16-12-2026: "deze balk mag er even uit".
        from django.conf import settings
        self.assertFalse(settings.INSTALLEERBALK)

    def test_geen_installeerbalkje_als_uitgezet(self):
        self.client.force_login(self.medewerker)
        with self.settings(INSTALLEERBALK=False):
            html = self.client.get(reverse("start")).content.decode()
        self.assertNotIn('id="installeer"', html)
        # De app blijft installeerbaar.
        self.assertIn('rel="manifest"', html)
        self.assertIn("app-installeren.js", html)

    def test_installatielink_zonder_inloggen(self):
        antwoord = self.client.get(reverse("installeren"))
        self.assertEqual(antwoord.status_code, 200)
        html = antwoord.content.decode()
        self.assertIn("<svg", html)  # de QR-code
        self.assertIn("http://testserver/installeren/", html)
        self.assertIn("Zet op beginscherm", html)
        self.assertNotIn(".mobileconfig", html)  # geen download meer
        self.assertNotIn('class="sidebar', html)

    def test_inlogscherm_wijst_naar_installatielink(self):
        self.assertIn(reverse("installeren"), self.client.get(reverse("inloggen")).content.decode())

    def test_beginschermnaam_is_de_groene_m(self):
        html = self.client.get(reverse("installeren")).content.decode()
        self.assertIn('<meta name="apple-mobile-web-app-title" content="De Groene M">', html)

    def test_beginschermicoon_ook_in_de_root(self):
        # iOS vraagt dit soms blind op; een 404 gaf een screenshot als icoon.
        for pad in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png"):
            antwoord = self.client.get(pad)
            self.assertEqual(antwoord.status_code, 200, pad)
            self.assertEqual(antwoord["Content-Type"], "image/png")
            self.assertTrue(antwoord.content.startswith(bytes.fromhex("89504e47")))  # PNG-handtekening

    def test_laadschermen_voor_iphone(self):
        # Zonder exact passende apple-touch-startup-image opent iOS op zwart.
        html = self.client.get(reverse("inloggen")).content.decode()
        self.assertGreaterEqual(html.count('rel="apple-touch-startup-image"'), 14)
        self.assertIn("(device-width: 402px) and (device-height: 874px)", html)
        for href in re.findall(r'apple-touch-startup-image" media="[^"]+" href="([^"]+)"', html):
            self.assertTrue(href.startswith("/static/img/opstart/"), href)

    def test_laadschermen_hebben_capable_tag_nodig(self):
        # Zonder deze tag slaat iOS de apple-touch-startup-images over.
        html = self.client.get(reverse("inloggen")).content.decode()
        self.assertIn('<meta name="apple-mobile-web-app-capable" content="yes">', html)

    def test_opstartscherm_staat_klaar(self):
        html = self.client.get(reverse("inloggen")).content.decode()
        self.assertIn('class="opstartscherm"', html)
        self.assertIn('sessionStorage.getItem("opgestart")', html)


class RolInstapperEnLegendTest(TestCase):
    """Bij Rol kiest de eigenaar ook Instapper of Legend (10-12-2026). Dat
    zijn geen eigen rechten: zie Medewerker.Soort."""

    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR
        )

    def setUp(self):
        self.client.force_login(self.maarten)

    def nieuw(self, **extra):
        gegevens = {"first_name": "Lot", "username": "lot", "kleur": "#336699",
                    "wachtwoord": "Sterk-wachtwoord-77", "vaste_werkdagen": [0, 1]}
        gegevens.update(extra)
        return self.client.post(reverse("medewerker_nieuw"), gegevens)

    def test_rol_heeft_vier_keuzes(self):
        html = self.client.get(reverse("medewerker_nieuw")).content.decode()
        for keuze in ("Eigenaar", "Medewerker", "Instapper", "Legend"):
            self.assertIn(f">{keuze}</option>", html)

    def test_instapper_heeft_geen_vaste_werkdagen(self):
        self.assertEqual(self.nieuw(rol="instapper").status_code, 302)
        lot = Medewerker.objects.get(username="lot")
        self.assertEqual(lot.rol, Medewerker.Rol.MEDEWERKER)
        self.assertEqual(lot.vaste_werkdagen, [])
        self.assertTrue(lot.is_active)
        self.assertEqual(lot.soort, Medewerker.Soort.INSTAPPER)
        self.assertEqual(self.client.get(reverse("team")).context["instappers"], [lot])

    def test_medewerker_zonder_werkdagen_wordt_afgekeurd(self):
        antwoord = self.nieuw(rol="medewerker", vaste_werkdagen=[])
        self.assertEqual(antwoord.status_code, 200)
        self.assertContains(antwoord, "Kies dan bij Rol voor Instapper")

    def test_legend_zonder_wachtwoord_kan_niet_inloggen(self):
        antwoord = self.nieuw(rol="legend", wachtwoord="", uit_dienst_sinds="2019-06-30")
        self.assertEqual(antwoord.status_code, 302)
        lot = Medewerker.objects.get(username="lot")
        self.assertFalse(lot.is_active)
        self.assertFalse(lot.has_usable_password())
        self.assertEqual(lot.uit_dienst_sinds, date(2019, 6, 30))
        self.assertEqual(self.client.get(reverse("team")).context["legends"], [lot])

    def test_legend_zonder_datum_krijgt_vandaag(self):
        self.nieuw(rol="legend")
        self.assertEqual(Medewerker.objects.get(username="lot").uit_dienst_sinds, timezone.localdate())

    def test_wachtwoord_blijft_verplicht_voor_de_rest(self):
        antwoord = self.nieuw(rol="medewerker", wachtwoord="")
        self.assertEqual(antwoord.status_code, 200)
        self.assertFalse(Medewerker.objects.filter(username="lot").exists())

    def test_legend_terug_naar_medewerker(self):
        oud = Medewerker.objects.create_user(
            "oud", password="x", first_name="Oud", is_active=False, uit_dienst_sinds=date(2020, 1, 1)
        )
        adres = reverse("medewerker_bewerken", args=[oud.pk])
        formulier = self.client.get(adres).context["formulier"]
        self.assertEqual(formulier["rol"].value(), Medewerker.Soort.LEGEND)
        antwoord = self.client.post(adres, {
            "first_name": "Oud", "username": "oud", "kleur": "#336699", "rol": "medewerker",
            "vaste_werkdagen": [0, 1, 2], "uit_dienst_sinds": "2020-01-01",
            "versie": versie_van(self.client, adres),
        })
        self.assertRedirects(antwoord, adres)
        oud.refresh_from_db()
        self.assertTrue(oud.is_active)
        self.assertIsNone(oud.uit_dienst_sinds)


@override_settings(TESTFUNCTIES=False)
class MeekijkenTest(TestCase):
    """Maarten, 11-12-2026: in de omgeving van een medewerker komen, maar
    alleen hij en Pieter. En duidelijk zien dat je in andermans account zit."""

    @classmethod
    def setUpTestData(cls):
        cls.maarten = Medewerker.objects.create_user(
            "maarten", password="x", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR, mag_meekijken=True
        )
        cls.els = Medewerker.objects.create_user("els", password="x", first_name="Els", rol=Medewerker.Rol.EIGENAAR)
        cls.sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")

    def pagina_van_sam(self):
        return self.client.get(reverse("medewerker_bewerken", args=[self.sam.pk]))

    def test_knop_alleen_voor_wie_mag_meekijken(self):
        self.client.force_login(self.maarten)
        self.assertContains(self.pagina_van_sam(), "Kijk mee als Sam")
        self.client.force_login(self.els)
        self.assertNotContains(self.pagina_van_sam(), "Kijk mee als Sam")
        self.assertEqual(self.client.post(reverse("wissel_naar", args=[self.sam.pk])).status_code, 404)

    def test_medewerker_met_vinkje_kan_het_niet(self):
        Medewerker.objects.filter(pk=self.sam.pk).update(mag_meekijken=True)
        self.client.force_login(Medewerker.objects.get(pk=self.sam.pk))
        self.assertEqual(self.client.post(reverse("wissel_naar", args=[self.maarten.pk])).status_code, 404)

    def test_geen_knop_bij_jezelf_of_een_andere_eigenaar(self):
        self.client.force_login(self.maarten)
        for persoon in (self.maarten, self.els):
            pagina = self.client.get(reverse("medewerker_bewerken", args=[persoon.pk]))
            self.assertNotContains(pagina, reverse("wissel_naar", args=[persoon.pk]))

    def test_balk_op_elk_scherm_en_terug_naar_de_medewerker(self):
        self.client.force_login(self.maarten)
        self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        for adres in (reverse("start"), reverse("mijn_profiel"), reverse("team")):
            pagina = self.client.get(adres)
            self.assertContains(pagina, 'class="meekijkbalk"')
            self.assertContains(pagina, "Je zit in het account van <strong>Sam</strong>")
            self.assertContains(pagina, "<title>Als Sam · ")
        antwoord = self.client.post(reverse("wissel_terug"))
        self.assertRedirects(antwoord, reverse("team_persoon", args=[self.sam.pk]))
        self.assertNotContains(self.client.get(reverse("start")), 'class="meekijkbalk"')

    def test_logboek(self):
        from .models import Meekijkmoment
        self.client.force_login(self.maarten)
        self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        moment = Meekijkmoment.objects.get()
        self.assertEqual((moment.eigenaar, moment.medewerker, moment.gestopt), (self.maarten, self.sam, None))
        self.client.post(reverse("wissel_terug"))
        moment.refresh_from_db()
        self.assertIsNotNone(moment.gestopt)

    @override_settings(PUSHMELDINGEN=True)
    def test_meldingen_aanzetten_tijdens_meekijken_doet_niets(self):
        from pushberichten.models import Abonnement
        self.client.force_login(self.maarten)
        self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        antwoord = self.client.post(
            reverse("push_aanmelden"),
            data='{"endpoint": "https://push.voorbeeld/1", "keys": {"p256dh": "a", "auth": "b"}}',
            content_type="application/json",
        )
        self.assertEqual(antwoord.status_code, 204)
        self.assertFalse(Abonnement.objects.exists())

    @override_settings(PUSHMELDINGEN=True)
    def test_app_toestel_blijft_van_de_eigenaar_tijdens_meekijken(self):
        from pushberichten.models import AppToestel
        token = "ExponentPushToken[abcdefghij123]"
        AppToestel.objects.create(token=token, medewerker=self.maarten, platform="ios")
        self.client.force_login(self.maarten)
        self.client.post(reverse("wissel_naar", args=[self.sam.pk]))
        self.client.post(
            reverse("push_app_aanmelden"),
            data='{"token": "%s", "platform": "ios"}' % token,
            content_type="application/json",
        )
        self.assertEqual(AppToestel.objects.get(token=token).medewerker, self.maarten)

    def test_commando_zet_het_recht(self):
        uit = StringIO()
        call_command("meekijken", "els", stdout=uit)
        self.assertTrue(Medewerker.objects.get(pk=self.els.pk).mag_meekijken)
        self.assertIn("Els (els)", uit.getvalue())
        call_command("meekijken", "els", "--uit", stdout=StringIO())
        self.assertFalse(Medewerker.objects.get(pk=self.els.pk).mag_meekijken)
        with self.assertRaises(CommandError):
            call_command("meekijken", "bestaatniet", stdout=StringIO())
