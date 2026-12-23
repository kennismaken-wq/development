"""Dossiers en posts: alleen de eigenaar, niets naar buiten zonder akkoord."""

import tempfile
import zipfile
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote, unquote

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from klussen.models import Bijlage, Klus
from medewerkers.models import Medewerker

from . import beelden, reel
from .models import Publicatie, PublicatieFoto


def jpeg(maat=(400, 500), kleur=(60, 120, 40)):
    buffer = BytesIO()
    Image.new("RGB", maat, kleur).save(buffer, "JPEG")
    return ContentFile(buffer.getvalue(), "tuin.jpg")


class Basis(TestCase):
    def setUp(self):
        media = tempfile.TemporaryDirectory()
        self.addCleanup(media.cleanup)
        instelling = override_settings(MEDIA_ROOT=media.name)
        instelling.enable()
        self.addCleanup(instelling.disable)
        self.media = Path(media.name)
        self.maarten = Medewerker.objects.create_user("maarten", first_name="Maarten", rol=Medewerker.Rol.EIGENAAR)
        self.sam = Medewerker.objects.create_user("sam", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER)
        self.klus = Klus.objects.create(naam="Geheimstraat 12", email="klant@example.com")
        self.fotos = [self.foto(self.klus) for _ in range(2)]
        self.client.force_login(self.maarten)

    def foto(self, klus):
        return Bijlage.objects.create(bestand=jpeg(), klus=klus, soort=Bijlage.Soort.FOTO)

    def maak(self, soort="klant"):
        publicatie = Publicatie.objects.create(klus=self.klus, soort=soort, gemaakt_door=self.maarten)
        for nummer, foto in enumerate(self.fotos):
            PublicatieFoto.objects.create(publicatie=publicatie, bijlage=foto, volgorde=nummer)
        return publicatie

    def opslaan(self, publicatie, actie="opslaan", **velden):
        pks = list(publicatie.fotos.values_list("pk", flat=True))
        gegevens = {"actie": actie, "volgorde": pks, "titel": "", "tekst": "", **velden}
        return self.client.post(reverse("publicatie_opslaan", args=[publicatie.pk]), gegevens)

    def met_reel(self, publicatie):
        publicatie.reel.save("x.mp4", ContentFile(b"0123456789"), save=False)
        publicatie.reel_stand = "klaar"
        publicatie.save()
        return self.media / publicatie.reel.name


class RechtenTest(Basis):
    def test_medewerker_komt_nergens_bij(self):
        publicatie = self.maak()
        self.met_reel(publicatie)
        foto = publicatie.fotos.first()
        self.client.force_login(self.sam)
        for naam, args in [
            ("publicatie_nieuw", [self.klus.pk]), ("publicatie", [publicatie.pk]), ("publicatie_fotos", [publicatie.pk]),
            ("publicatie_beeld", [publicatie.pk, foto.pk]), ("publicatie_reel", [publicatie.pk]),
            ("publicatie_reel_stand", [publicatie.pk]), ("publicatie_download", [publicatie.pk]),
            ("publicatie_vanaf_foto", []), ("publicaties", []), ("publicatie_nieuw_los", []),
        ]:
            self.assertEqual(self.client.get(reverse(naam, args=args)).status_code, 404, naam)
        self.assertEqual(self.client.post(reverse("publicatie_vanaf_foto")).status_code, 404)
        for naam in ("publicatie_opslaan", "publicatie_intrekken", "publicatie_verwijderen"):
            self.assertEqual(self.client.post(reverse(naam, args=[publicatie.pk])).status_code, 404, naam)
        # Ook niet via de gewone mediaweg.
        self.assertEqual(self.client.get(reverse("media_bestand", args=[publicatie.reel.name])).status_code, 404)
        self.assertNotContains(self.client.get(self.klus.get_absolute_url()), "Post voor social media")
        self.assertNotContains(self.client.get(reverse("fotos")), "Maak nieuwe post")

    def test_eigenaar_ziet_de_ingangen(self):
        antwoord = self.client.get(self.klus.get_absolute_url())
        self.assertContains(antwoord, reverse("publicatie_nieuw", args=[self.klus.pk]))
        self.assertContains(antwoord, 'id="foto-popup-deelkeuze"')
        self.assertNotContains(antwoord, "Alleen deze foto")
        self.assertContains(self.client.get(reverse("fotos")), "<title>Media")


class MakenTest(Basis):
    def test_kiezen_neemt_alleen_fotos_van_deze_klus(self):
        vreemd = self.foto(Klus.objects.create(naam="Ander"))
        self.client.post(
            reverse("publicatie_nieuw", args=[self.klus.pk]),
            {"soort": "social", "foto": [self.fotos[0].pk, vreemd.pk, "x"]},
        )
        publicatie = Publicatie.objects.get()
        self.assertTrue(publicatie.is_social)
        self.assertEqual([f.bijlage for f in publicatie.fotos.all()], [self.fotos[0]])

    def test_zonder_fotos_of_te_veel(self):
        url = reverse("publicatie_nieuw", args=[self.klus.pk])
        self.assertContains(self.client.post(url, {"soort": "klant"}), "Kies eerst")
        with patch.dict(Publicatie.MAX_FOTOS, {"klant": 1}):
            self.assertContains(self.client.post(url, {"soort": "klant", "foto": [f.pk for f in self.fotos]}), "hoogstens 1")
        self.assertFalse(Publicatie.objects.exists())

    def deel_foto(self, foto, soort="social"):
        src = reverse("media_bestand", args=[foto.bestand.name])
        return self.client.post(reverse("publicatie_vanaf_foto"), {"src": src, "soort": soort}, follow=True)

    def test_deelknop_opent_de_tijdlijn_met_deze_foto_gekozen(self):
        antwoord = self.deel_foto(self.fotos[0])
        self.assertTemplateUsed(antwoord, "delen/kiezen.html")
        self.assertEqual((antwoord.context["klus"], antwoord.context["soort"]), (self.klus, "social"))
        gekozen = [f for dag in antwoord.context["dagen"] for f in dag["fotos"] if f.gekozen]
        self.assertEqual(gekozen, [self.fotos[0]])
        # Alleen kijken laat geen leeg concept achter.
        self.assertFalse(Publicatie.objects.exists())

    def test_tijdlijn_per_dag_nieuwste_eerst(self):
        dag = self.fotos[0].datum
        Bijlage.objects.filter(pk=self.fotos[0].pk).update(datum=dag - timedelta(days=3))
        antwoord = self.client.get(reverse("publicatie_nieuw", args=[self.klus.pk]))
        self.assertEqual([d["datum"] for d in antwoord.context["dagen"]], [dag, dag - timedelta(days=3)])

    def test_nieuwe_foto_schuift_op_datum_tenzij_je_zelf_schoof(self):
        publicatie = self.maak()
        oud = self.foto(self.klus)
        Bijlage.objects.filter(pk=oud.pk).update(datum=oud.datum - timedelta(days=9))
        url = reverse("publicatie_fotos", args=[publicatie.pk])
        alle = [*self.fotos, oud]
        self.client.post(url, {"foto": [f.pk for f in alle]})
        self.assertEqual([f.bijlage for f in publicatie.fotos.all()], [oud, *self.fotos])
        self.client.post(url, {"foto": [f.pk for f in self.fotos]})
        self.opslaan(publicatie, volgorde=[f.pk for f in reversed(publicatie.fotos.all())])
        self.client.post(url, {"foto": [f.pk for f in alle]})
        self.assertEqual([f.bijlage for f in publicatie.fotos.all()], [self.fotos[1], self.fotos[0], oud])

    def test_alleen_een_klant_krijgt_een_tekst_erbij(self):
        klant, social = self.maak("klant"), self.maak("social")
        self.assertContains(self.client.get(klant.get_absolute_url()), 'name="tekst"')
        self.assertNotContains(self.client.get(social.get_absolute_url()), 'name="tekst"')
        # Zonder dat veld worden de labels en teksten op de foto's wel bewaard.
        foto = social.fotos.first()
        self.client.post(
            reverse("publicatie_opslaan", args=[social.pk]),
            {"actie": "verder", "volgorde": [foto.pk], f"label-{foto.pk}": "na", f"tekst-{foto.pk}": "Klaar"},
        )
        foto.refresh_from_db()
        self.assertEqual((foto.label, foto.tekst), ("na", "Klaar"))

    def test_drie_stappen(self):
        publicatie = self.maak()
        url = publicatie.get_absolute_url()
        self.assertTemplateUsed(self.client.get(url), "delen/_tekst.html")
        antwoord = self.opslaan(publicatie, "verder", tekst="Klaar")
        self.assertRedirects(antwoord, f"{url}?stap=3")
        controle = self.client.get(f"{url}?stap=3")
        self.assertTemplateUsed(controle, "delen/_delen.html")
        self.assertNotContains(controle, "mailto:")
        # Stap 3 stuurt alleen een actie mee: de tekst blijft staan.
        self.client.post(reverse("publicatie_opslaan", args=[publicatie.pk]), {"actie": "akkoord"})
        publicatie.refresh_from_db()
        self.assertEqual((publicatie.tekst, publicatie.akkoord), ("Klaar", True))
        self.assertContains(self.client.get(url), "mailto:")

    def test_losse_foto_zonder_klus_de_hele_weg(self):
        los, nog_een = self.foto(None), self.foto(None)
        for soort in ("social", "klant"):
            self.assertIsNone(self.deel_foto(los, soort).context["klus"])
            antwoord = self.client.post(
                reverse("publicatie_nieuw_los"), {"soort": soort, "foto": [los.pk]}, follow=True
            )
            publicatie = antwoord.context["publicatie"]
            self.assertIsNone(publicatie.klus)
            self.assertContains(antwoord, "Uit Media")
            url = reverse("publicatie_fotos", args=[publicatie.pk])
            te_kiezen = {f.pk for dag in self.client.get(url).context["dagen"] for f in dag["fotos"]}
            # Een klant krijgt niet per ongeluk de tuin van een ander.
            los_en_klus = {los.pk, nog_een.pk, *(f.pk for f in self.fotos)}
            self.assertEqual(te_kiezen, los_en_klus if soort == "social" else {los.pk, nog_een.pk})
            self.client.post(url, {"foto": [los.pk, nog_een.pk, self.fotos[0].pk]})
            self.assertEqual(publicatie.fotos.count(), 3 if soort == "social" else 2)
            self.opslaan(publicatie, "akkoord")
            self.assertEqual(self.client.get(publicatie.get_absolute_url()).status_code, 200)
            self.assertEqual(self.client.get(reverse("publicatie_download", args=[publicatie.pk])).status_code, 200)
            self.assertContains(self.client.get(reverse("publicaties")), publicatie.get_absolute_url())
            self.assertRedirects(
                self.client.post(reverse("publicatie_verwijderen", args=[publicatie.pk])), reverse("publicaties")
            )
        self.assertTrue(Bijlage.objects.filter(pk=los.pk).exists())

    def test_nieuwe_post_vanuit_media_met_alles_door_elkaar(self):
        scherm = self.client.get(reverse("fotos"))
        self.assertContains(scherm, "Maak nieuwe post")
        self.assertContains(scherm, f'data-pk="{self.fotos[0].pk}"')
        los = self.foto(None)
        ander = self.foto(Klus.objects.create(naam="Ander"))
        keuze = [los.pk, self.fotos[0].pk, ander.pk]
        antwoord = self.client.post(reverse("publicatie_nieuw_los"), {"soort": "social", "foto": keuze}, follow=True)
        self.assertTemplateUsed(antwoord, "delen/_tekst.html")  # meteen stap 2
        publicatie = Publicatie.objects.get()
        self.assertIsNone(publicatie.klus)
        self.assertEqual({f.bijlage_id for f in publicatie.fotos.all()}, set(keuze))
        self.assertNotContains(self.client.get(reverse("publicaties")), "losse foto")

    def test_post_uit_media_staat_bij_elke_klus_met_een_foto_erin(self):
        ander, buiten = Klus.objects.create(naam="Ander"), Klus.objects.create(naam="Buiten")
        keuze = [*(f.pk for f in self.fotos), self.foto(ander).pk, self.foto(None).pk]
        self.client.post(reverse("publicatie_nieuw_los"), {"soort": "social", "foto": keuze})
        post = Publicatie.objects.get()
        for klus, verwacht in [(self.klus, [post]), (ander, [post]), (buiten, [])]:
            antwoord = self.client.get(klus.get_absolute_url())
            self.assertEqual(list(antwoord.context["publicaties"]), verwacht)
        self.assertContains(self.client.get(ander.get_absolute_url()), post.get_absolute_url())

    def test_tijdlijn_toont_een_oude_gekozen_foto_ook_boven_het_maximum(self):
        publicatie = self.maak()
        Bijlage.objects.filter(pk=self.fotos[0].pk).update(datum=self.fotos[0].datum - timedelta(days=900))
        with patch("delen.views.TIJDLIJN_MAX", 1):
            dagen = self.client.get(reverse("publicatie_fotos", args=[publicatie.pk])).context["dagen"]
        self.assertEqual([f.pk for dag in dagen for f in dag["fotos"]], [self.fotos[1].pk, self.fotos[0].pk])

    def test_vanzelf_opslaan(self):
        publicatie = self.maak()
        self.met_reel(publicatie)
        antwoord = self.opslaan(publicatie, "vanzelf", titel="Typend")
        self.assertEqual(antwoord.json(), {"ok": True})
        publicatie.refresh_from_db()
        self.assertEqual((publicatie.titel, publicatie.reel_stand), ("Typend", ""))
        self.opslaan(publicatie, "akkoord", titel="Typend")
        self.assertEqual(self.opslaan(publicatie, "vanzelf", titel="Te laat").status_code, 409)
        publicatie.refresh_from_db()
        self.assertEqual(publicatie.titel, "Typend")

    def test_opslaan_teksten_labels_en_volgorde(self):
        publicatie = self.maak()
        een, twee = publicatie.fotos.all()
        self.opslaan(publicatie, titel="Nieuwe tuin", tekst="Mooi", volgorde=[twee.pk, een.pk],
                     **{f"label-{twee.pk}": "voor", f"label-{een.pk}": "raar", f"tekst-{een.pk}": "Klaar"})
        self.assertEqual(list(publicatie.fotos.all()), [twee, een])
        een.refresh_from_db()
        twee.refresh_from_db()
        self.assertEqual((twee.label, een.label, een.tekst), ("voor", "", "Klaar"))

    def test_fotos_wijzigen_houdt_teksten_en_trekt_akkoord_in(self):
        publicatie = self.maak()
        publicatie.fotos.filter(bijlage=self.fotos[0]).update(tekst="Blijft")
        self.opslaan(publicatie, "akkoord")
        nieuw = self.foto(self.klus)
        self.client.post(reverse("publicatie_fotos", args=[publicatie.pk]), {"foto": [self.fotos[0].pk, nieuw.pk]})
        publicatie.refresh_from_db()
        self.assertFalse(publicatie.akkoord)
        self.assertEqual({f.bijlage_id for f in publicatie.fotos.all()}, {self.fotos[0].pk, nieuw.pk})


class AkkoordTest(Basis):
    def test_klantlink_werkt_alleen_met_akkoord(self):
        publicatie = self.maak()
        foto = publicatie.fotos.first()
        self.met_reel(publicatie)
        adressen = [
            reverse("dossier", args=[publicatie.sleutel]),
            reverse("dossier_foto", args=[publicatie.sleutel, foto.pk]),
            reverse("dossier_video", args=[publicatie.sleutel]),
            reverse("dossier_download", args=[publicatie.sleutel]),
        ]
        self.client.logout()
        for adres in adressen:
            self.assertEqual(self.client.get(adres).status_code, 404)
        Publicatie.objects.update(akkoord_op=timezone.now())
        for adres in adressen:
            antwoord = self.client.get(adres)
            self.assertEqual(antwoord.status_code, 200)
            self.assertIn("noindex", antwoord["X-Robots-Tag"])
            antwoord.close()
        # Klusnaam en adres horen niet in een link die doorgestuurd kan worden.
        self.assertNotContains(self.client.get(adressen[0]), "Geheimstraat")
        self.client.force_login(self.maarten)
        self.client.post(reverse("publicatie_intrekken", args=[publicatie.pk]))
        self.client.logout()
        for adres in adressen:
            self.assertEqual(self.client.get(adres).status_code, 404)

    def test_mail_aan_de_klant_staat_klaar_met_de_link(self):
        publicatie = self.maak()
        self.opslaan(publicatie, "akkoord")
        mail = self.client.get(publicatie.get_absolute_url()).context["mail_link"]
        self.assertTrue(mail.startswith("mailto:klant@example.com?subject="))
        self.assertIn(quote(reverse("dossier", args=[publicatie.sleutel])), unquote(mail))
        self.assertNotIn("{", mail)

    def test_social_is_nooit_openbaar(self):
        publicatie = self.maak("social")
        self.opslaan(publicatie, "akkoord")
        self.assertEqual(self.client.get(reverse("dossier", args=[publicatie.sleutel])).status_code, 404)

    def test_download_pas_na_akkoord(self):
        publicatie = self.maak("social")
        url = reverse("publicatie_download", args=[publicatie.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        self.opslaan(publicatie, "akkoord")
        antwoord = self.client.get(url)
        with zipfile.ZipFile(BytesIO(b"".join(antwoord.streaming_content))) as pak:
            self.assertEqual(pak.namelist(), ["01.jpg", "02.jpg"])
            self.assertEqual(Image.open(pak.open("01.jpg")).size, beelden.POST)

    def test_na_akkoord_verandert_opslaan_niets(self):
        publicatie = self.maak()
        self.opslaan(publicatie, "akkoord", titel="Goed")
        self.opslaan(publicatie, titel="Anders")
        publicatie.refresh_from_db()
        self.assertEqual((publicatie.titel, publicatie.akkoord), ("Goed", True))

    def test_verwijderde_foto_trekt_akkoord_en_reel_in(self):
        publicatie = self.maak()
        bestand = self.met_reel(publicatie)
        Publicatie.objects.update(akkoord_op=timezone.now())
        with self.captureOnCommitCallbacks(execute=True):
            self.fotos[0].delete()
        publicatie.refresh_from_db()
        self.assertFalse(publicatie.akkoord)
        self.assertEqual(publicatie.reel_stand, "")
        self.assertFalse(bestand.exists())

    def test_verwijderen_laat_de_klusfotos_staan(self):
        publicatie = self.maak()
        bestand = self.met_reel(publicatie)
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(reverse("publicatie_verwijderen", args=[publicatie.pk]))
        self.assertEqual(self.klus.bijlagen.count(), 2)
        self.assertFalse(bestand.exists())


class ReelTest(Basis):
    def test_starten_en_akkoord_wacht_tot_hij_klaar_is(self):
        publicatie = self.maak("social")
        with patch("delen.reel._los_proces") as proces, self.captureOnCommitCallbacks(execute=True):
            self.opslaan(publicatie, "reel")
        publicatie.refresh_from_db()
        proces.assert_called_once_with(publicatie.pk, publicatie.reel_opdracht)
        self.assertEqual(publicatie.reel_nu, "bezig")
        self.opslaan(publicatie, "akkoord")
        publicatie.refresh_from_db()
        self.assertFalse(publicatie.akkoord)

    def test_wijziging_gooit_de_reel_weg_gelijk_opslaan_niet(self):
        publicatie = self.maak()
        bestand = self.met_reel(publicatie)
        self.opslaan(publicatie)
        publicatie.refresh_from_db()
        self.assertEqual(publicatie.reel_stand, "klaar")
        with self.captureOnCommitCallbacks(execute=True):
            self.opslaan(publicatie, titel="Nieuw")
        publicatie.refresh_from_db()
        self.assertEqual((publicatie.reel_stand, publicatie.titel), ("", "Nieuw"))
        self.assertFalse(bestand.exists())

    def test_vastgelopen_reel_telt_als_mislukt(self):
        publicatie = self.maak()
        publicatie.reel_stand = "bezig"
        publicatie.reel_gestart = timezone.now() - Publicatie.REEL_MAX_DUUR * 2
        self.assertEqual(publicatie.reel_nu, "mislukt")

    def test_verouderde_opdracht_laat_niets_achter(self):
        publicatie = self.maak()
        Publicatie.objects.update(reel_opdracht="oud", reel_stand="bezig")

        def intussen_gewijzigd(dias, doel):
            Path(doel).write_bytes(b"video")
            Publicatie.objects.update(reel_opdracht="nieuw")

        with patch("delen.beelden.maak_reel", side_effect=intussen_gewijzigd):
            reel.maak(publicatie.pk, "oud")
        publicatie.refresh_from_db()
        self.assertFalse(publicatie.reel)
        self.assertEqual(list(self.media.glob("reels/*")), [])

    def test_mislukte_reel_wordt_gemeld(self):
        publicatie = self.maak()
        Publicatie.objects.update(reel_opdracht="a", reel_stand="bezig")
        with patch("delen.beelden.maak_reel", side_effect=RuntimeError), self.assertLogs("delen.reel", "ERROR"):
            reel.maak(publicatie.pk, "a")
        publicatie.refresh_from_db()
        self.assertEqual(publicatie.reel_nu, "mislukt")

    def test_video_in_stukken_voor_de_iphone(self):
        publicatie = self.maak()
        self.met_reel(publicatie)
        url = reverse("publicatie_reel", args=[publicatie.pk])
        for bereik, inhoud, kop in [
            ("bytes=0-1", b"01", "bytes 0-1/10"), ("bytes=8-", b"89", "bytes 8-9/10"), ("bytes=-3", b"789", "bytes 7-9/10"),
        ]:
            antwoord = self.client.get(url, headers={"Range": bereik})
            self.assertEqual((antwoord.status_code, antwoord["Content-Range"]), (206, kop))
            self.assertEqual(b"".join(antwoord.streaming_content), inhoud)
        self.assertEqual(self.client.get(url, headers={"Range": "bytes=10-"}).status_code, 416)

    def test_echte_reel(self):
        """De hele weg, met ffmpeg: twee foto's worden een mp4."""
        publicatie = self.maak("social")
        Publicatie.objects.update(reel_opdracht="a", reel_stand="bezig")
        with patch("delen.beelden.SECONDEN_PER_FOTO", 0.8), patch("delen.beelden.OVERGANG", 0.2):
            reel.maak(publicatie.pk, "a")
        publicatie.refresh_from_db()
        self.assertEqual(publicatie.reel_stand, "klaar")
        self.assertEqual((self.media / publicatie.reel.name).read_bytes()[4:8], b"ftyp")


class BeeldTest(Basis):
    def test_alle_maten_en_lange_teksten(self):
        for maat in [(2000, 700), (600, 2000), (900, 900)]:
            pad = self.media / "x.jpg"
            pad.write_bytes(jpeg(maat).read())
            for doel in (beelden.POST, beelden.REEL):
                beeld = beelden.maak_beeld(pad, doel, "Voor", "woord " * 60, "Hottentottententententoonstelling" * 3)
                self.assertEqual(beeld.size, doel)

    def test_wit_blijft_leesbaar_op_een_lichte_foto(self):
        with tempfile.TemporaryDirectory() as map_naam:
            pad = Path(map_naam) / "licht.jpg"
            Image.new("RGB", (3000, 1000), "white").save(pad)
            for doel in (beelden.POST, beelden.REEL):
                beeld = beelden.maak_beeld(pad, doel, "Voor", "Een regel tekst")
                # Links van de kop en van de naam: daar staat alleen de foto.
                for y in (beelden.BOVEN[doel] + 60, beelden.ONDER[doel] - 40):
                    self.assertLessEqual(max(beeld.getpixel((20, y))), beelden.HOOGSTENS + 6)
                self.assertGreater(min(beeld.getpixel((20, doel[1] // 2 + 100))), 140)

    def test_emoji_gaan_van_het_beeld_af(self):
        self.assertEqual(beelden.zonder_emoji("Klaar 🌿 voor € 5 ❤️!"), "Klaar voor € 5 !")
