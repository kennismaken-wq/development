import json
from unittest.mock import MagicMock, patch

from django.test import TestCase, override_settings
from django.urls import reverse
from pywebpush import WebPushException

from medewerkers.models import Medewerker

from . import versturen
from .models import Abonnement, AppToestel, Sleutelpaar

ENDPOINT = "https://web.push.apple.com/abc123"


class PushTestBasis(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sam = Medewerker.objects.create_user(
            "sam", password="test1234", first_name="Sam", rol=Medewerker.Rol.MEDEWERKER
        )

    def setUp(self):
        self.client.force_login(self.sam)

    def abonnement(self, **velden):
        return Abonnement.objects.create(medewerker=self.sam, endpoint=ENDPOINT, p256dh="p", auth="a", **velden)


class AanmeldenTest(PushTestBasis):
    def test_sleutel_wordt_eenmalig_gemaakt(self):
        eerste = self.client.get(reverse("push_sleutel")).json()["sleutel"]
        tweede = self.client.get(reverse("push_sleutel")).json()["sleutel"]
        self.assertEqual(eerste, tweede)
        self.assertEqual(Sleutelpaar.objects.count(), 1)
        self.assertEqual(len(eerste), 87)  # 65 bytes, base64url zonder =

    def test_aanmelden_bewaart_toestel(self):
        antwoord = self.client.post(
            reverse("push_aanmelden"),
            json.dumps({"endpoint": ENDPOINT, "keys": {"p256dh": "p", "auth": "a"}}),
            content_type="application/json",
        )
        self.assertEqual(antwoord.status_code, 204)
        self.assertEqual(Abonnement.objects.get().medewerker, self.sam)

    def test_geen_vreemd_adres(self):
        antwoord = self.client.post(
            reverse("push_aanmelden"),
            json.dumps({"endpoint": "http://ergens/", "keys": {"p256dh": "p", "auth": "a"}}),
            content_type="application/json",
        )
        self.assertEqual(antwoord.status_code, 400)
        self.assertFalse(Abonnement.objects.exists())

    def test_inloggen_verplicht(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("push_sleutel")).status_code, 302)

    @override_settings(PUSHMELDINGEN=False)
    def test_uit_als_pushmeldingen_uit_staan(self):
        self.assertEqual(self.client.get(reverse("push_sleutel")).status_code, 404)
        html = self.client.get(reverse("start")).content.decode()
        self.assertNotIn('id="meldingen-aan"', html)
        self.assertNotIn("pushmelding.js", html)

    def test_knop_en_script_op_develop(self):
        html = self.client.get(reverse("start")).content.decode()
        self.assertIn('id="meldingen-aan"', html)
        self.assertIn("pushmelding.js", html)
        self.assertNotIn('id="meldingen-aan"', self.client.get(reverse("klussen")).content.decode())

    def test_service_worker_toont_meldingen(self):
        js = self.client.get("/sw.js").content.decode()
        self.assertIn('addEventListener("push"', js)
        self.assertIn('addEventListener("notificationclick"', js)


class EchteVersleutelingTest(PushTestBasis):
    """webpush écht laten versleutelen en ondertekenen met ons opgeslagen
    sleutelpaar; alleen het verzoek naar Apple/Google wordt onderschept."""

    def test_versleutelt_en_ondertekent(self):
        import base64

        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import ec

        toestel = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
            serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
        )
        b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
        abo = Abonnement.objects.create(
            medewerker=self.sam, endpoint=ENDPOINT, p256dh=b64(toestel), auth=b64(b"0123456789abcdef")
        )
        with patch("pywebpush.requests.post") as post:
            post.return_value = MagicMock(status_code=201)
            self.assertTrue(versturen.stuur(abo, "Titel", "Tekst"))
        url = post.call_args.args[0]
        kop = post.call_args.kwargs["headers"]
        self.assertEqual(url, ENDPOINT)
        self.assertIn("vapid", kop["Authorization"].lower())
        self.assertIn(versturen.sleutelpaar().publiek, kop["Authorization"])
        self.assertEqual(kop["Content-Encoding"], "aes128gcm")


@patch("pushberichten.versturen.webpush")
class VersturenTest(PushTestBasis):
    def test_melding_gaat_naar_het_toestel(self, webpush):
        abo = self.abonnement()
        self.assertTrue(versturen.stuur(abo, "Titel", "Tekst"))
        webpush.assert_called_once()
        self.assertEqual(webpush.call_args.kwargs["subscription_info"]["endpoint"], ENDPOINT)

    def test_opgezegd_toestel_wordt_opgeruimd(self, webpush):
        webpush.side_effect = WebPushException("weg", response=MagicMock(status_code=410))
        abo = self.abonnement()
        self.assertFalse(versturen.stuur(abo, "Titel", "Tekst"))
        self.assertFalse(Abonnement.objects.exists())


class PushZonderTestfunctiesTest(PushTestBasis):
    """Maartens omgeving met KLUSAPP_PUSHMELDINGEN=1: aanmelden kan ook
    zonder TESTFUNCTIES."""

    @override_settings(TESTFUNCTIES=False, PUSHMELDINGEN=True)
    def test_aanmelden_zonder_testfuncties(self):
        self.assertEqual(self.client.get(reverse("push_sleutel")).status_code, 200)
        self.assertIn("pushmelding.js", self.client.get(reverse("start")).content.decode())

    def test_testmelding_na_sluiten_bestaat_niet_meer(self):
        self.assertEqual(self.client.post("/push/status/", {"stand": "dicht"}).status_code, 404)
        self.assertFalse(hasattr(versturen, "plan_na_sluiten"))


APP_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 26_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) DeGroeneMApp/1"
TOKEN = "ExponentPushToken[abcDEF0123456789xyz]"


class InDeAppTest(PushTestBasis):
    """De site in de app uit de stores (klusapp-app/) herkent zichzelf aan
    het user-agent; in de browser verandert er niets."""

    def test_in_de_app_geen_webpush_en_geen_installeerbalk(self):
        html = self.client.get(reverse("start"), HTTP_USER_AGENT=APP_UA).content.decode()
        self.assertIn('<html lang="nl" class="in-app">', html)
        self.assertIn("app-brug.js", html)
        self.assertNotIn("pushmelding.js", html)
        self.assertNotIn("app-installeren.js", html)
        self.assertNotIn('id="installeer"', html)
        self.assertIn('id="meldingen-aan"', html)
        self.assertIn('name="csrf-token"', html)

    def test_in_de_browser_alles_zoals_het_was(self):
        html = self.client.get(reverse("start"), HTTP_USER_AGENT="Mozilla/5.0 (iPhone) Safari").content.decode()
        self.assertIn('<html lang="nl">', html)
        self.assertNotIn("app-brug.js", html)
        self.assertIn("pushmelding.js", html)
        self.assertIn("app-installeren.js", html)

    def test_inlogscherm_in_de_app_zonder_installatielink(self):
        self.client.logout()
        html = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=APP_UA).content.decode()
        self.assertIn("app-brug.js", html)
        self.assertNotIn(reverse("installeren"), html)
        browser = self.client.get(reverse("inloggen")).content.decode()
        self.assertIn(reverse("installeren"), browser)


class AppAanmeldenTest(PushTestBasis):
    def post(self, data):
        return self.client.post(
            reverse("push_app_aanmelden"),
            data if isinstance(data, str) else json.dumps(data),
            content_type="application/json",
        )

    def test_toestel_wordt_bewaard(self):
        self.assertEqual(self.post({"token": TOKEN, "platform": "ios"}).status_code, 204)
        toestel = AppToestel.objects.get()
        self.assertEqual((toestel.medewerker, toestel.token, toestel.platform), (self.sam, TOKEN, "ios"))

    def test_ander_op_dezelfde_telefoon_neemt_het_over(self):
        self.post({"token": TOKEN, "platform": "ios"})
        lot = Medewerker.objects.create_user("lot", password="test1234", rol=Medewerker.Rol.MEDEWERKER)
        self.client.force_login(lot)
        self.post({"token": TOKEN, "platform": "ios"})
        self.assertEqual(AppToestel.objects.get().medewerker, lot)

    def test_vreemde_tokens_geweigerd(self):
        for data in ({"token": "https://evil.example"}, {"token": 12}, {}, "geen json", "[1]"):
            with self.subTest(data=data):
                self.assertEqual(self.post(data).status_code, 400)
        self.assertFalse(AppToestel.objects.exists())

    def test_onbekend_platform_wordt_leeg(self):
        self.post({"token": TOKEN, "platform": "windows"})
        self.assertEqual(AppToestel.objects.get().platform, "")

    def test_inloggen_verplicht(self):
        self.client.logout()
        self.assertEqual(self.post({"token": TOKEN}).status_code, 302)
        self.assertFalse(AppToestel.objects.exists())

    @override_settings(PUSHMELDINGEN=False)
    def test_uit_als_pushmeldingen_uit_staan(self):
        self.assertEqual(self.post({"token": TOKEN}).status_code, 404)


@patch("pushberichten.versturen.requests.post")
class AppVersturenTest(PushTestBasis):
    def toestel(self):
        return AppToestel.objects.create(medewerker=self.sam, token=TOKEN, platform="ios")

    def test_melding_gaat_via_expo(self, post):
        post.return_value = MagicMock(status_code=200, json=lambda: {"data": {"status": "ok", "id": "x"}})
        self.assertTrue(versturen.stuur_app(self.toestel(), "Titel", "Tekst", "/klussen/1/chat/", tag="klus-1"))
        self.assertEqual(post.call_args.args[0], versturen.EXPO_PUSH_URL)
        bericht = post.call_args.kwargs["json"]
        self.assertEqual(bericht["to"], TOKEN)
        self.assertEqual(bericht["data"], {"url": "/klussen/1/chat/"})
        self.assertEqual(bericht["tag"], "klus-1")
        self.assertNotIn("Authorization", post.call_args.kwargs["headers"])

    @override_settings(EXPO_TOKEN="geheim")
    def test_toegangstoken_gaat_mee(self, post):
        post.return_value = MagicMock(status_code=200, json=lambda: {"data": {"status": "ok"}})
        versturen.stuur_app(self.toestel(), "Titel", "Tekst")
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "Bearer geheim")

    def test_verwijderde_app_wordt_opgeruimd(self, post):
        post.return_value = MagicMock(
            status_code=200,
            json=lambda: {"data": {"status": "error", "details": {"error": "DeviceNotRegistered"}}},
        )
        self.assertFalse(versturen.stuur_app(self.toestel(), "Titel", "Tekst"))
        self.assertFalse(AppToestel.objects.exists())

    def test_netwerkfout_breekt_niets(self, post):
        post.side_effect = OSError("geen netwerk")
        self.assertFalse(versturen.stuur_app(self.toestel(), "Titel", "Tekst"))
        self.assertTrue(AppToestel.objects.exists())

    @patch("pushberichten.versturen.stuur", return_value=True)
    def test_naar_medewerkers_bereikt_browser_en_app(self, stuur, post):
        post.return_value = MagicMock(status_code=200, json=lambda: {"data": {"status": "ok"}})
        self.abonnement()
        self.toestel()
        self.assertEqual(versturen.naar_medewerkers([self.sam], "Titel", "Tekst"), 2)
        stuur.assert_called_once()
        post.assert_called_once()
