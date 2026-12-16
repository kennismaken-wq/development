"""De privacyverklaring: openbaar, en te vinden vanuit het inlogscherm en Mijn
profiel. Apple en Google eisen een link in de store én in de app zelf."""
from django.test import TestCase
from django.urls import reverse

from medewerkers.models import Medewerker


class PrivacyTest(TestCase):
    def test_openbaar_zonder_inloggen(self):
        antwoord = self.client.get(reverse("privacy"))
        self.assertEqual(antwoord.status_code, 200)
        self.assertContains(antwoord, "Privacyverklaring")
        self.assertContains(antwoord, "kennismaken@handigerai.nl")

    def test_link_op_inlogscherm_ook_in_de_app(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT="Mozilla/5.0 DeGroeneMApp/1")
        self.assertContains(antwoord, reverse("privacy"))

    def test_link_op_mijn_profiel(self):
        sam = Medewerker.objects.create_user("sam", password="x", first_name="Sam")
        self.client.force_login(sam)
        self.assertContains(self.client.get(reverse("mijn_profiel")), reverse("privacy"))
