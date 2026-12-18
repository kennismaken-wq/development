"""In de app uit de stores (Vakwerk) gedraagt de site zich als een app: geen
knijpzoom. In de browser blijft zoomen kunnen (toegankelijkheid)."""
from django.test import TestCase
from django.urls import reverse

APP = "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 DeGroeneMApp/1"


class AppModusTest(TestCase):
    def test_in_de_app_geen_zoom(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=APP)
        self.assertContains(antwoord, 'class="in-app vakwerk-algemeen"')
        self.assertContains(antwoord, "user-scalable=no")

    def test_in_de_app_algemeen_inlogscherm(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=APP)
        self.assertContains(antwoord, "handigerai-h-wit")
        self.assertContains(antwoord, "Log in met het account van je werkgever")
        self.assertNotContains(antwoord, 'class="merk" src="/static/img/logo-de-groene-m-licht')
        self.assertContains(antwoord, "@view-transition")

    def test_na_eerste_keer_inloggen_onthoudt_de_app_het_bedrijf(self):
        from django.contrib.auth import get_user_model
        gebruiker = get_user_model().objects.create_user(username="jan", password="geheim-wachtwoord-1")
        self.client.force_login(gebruiker)
        antwoord = self.client.get(reverse("privacy"), HTTP_USER_AGENT=APP)
        self.assertIn("vakwerk_bedrijf", antwoord.cookies)
        # Echt uitloggen zoals in de app (client.logout() wist alle cookies).
        self.client.post(reverse("uitloggen"), HTTP_USER_AGENT=APP)
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=APP)
        self.assertContains(antwoord, "logo-de-groene-m-licht")
        self.assertNotContains(antwoord, "handigerai-h-wit")
        self.assertNotContains(antwoord, "vakwerk-algemeen")

    def test_in_de_browser_geen_bedrijfscookie(self):
        from django.contrib.auth import get_user_model
        gebruiker = get_user_model().objects.create_user(username="piet", password="geheim-wachtwoord-1")
        self.client.force_login(gebruiker)
        antwoord = self.client.get(reverse("privacy"), HTTP_USER_AGENT="Mozilla/5.0 Safari/605.1")
        self.assertNotIn("vakwerk_bedrijf", antwoord.cookies)

    def test_in_de_browser_inlogscherm_van_het_bedrijf(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT="Mozilla/5.0 (iPhone) Safari/605.1")
        self.assertContains(antwoord, "logo-de-groene-m-licht")
        self.assertNotContains(antwoord, "handigerai-h-wit")
        self.assertNotContains(antwoord, "@view-transition")

    def test_in_de_browser_wel_zoom(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT="Mozilla/5.0 (iPhone) Safari/605.1")
        self.assertNotContains(antwoord, "user-scalable=no")
        self.assertNotContains(antwoord, 'class="in-app"')
