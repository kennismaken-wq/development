"""In de app uit de stores (Vakwerk) gedraagt de site zich als een app: geen
knijpzoom. In de browser blijft zoomen kunnen (toegankelijkheid)."""
from django.test import TestCase
from django.urls import reverse

APP = "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 DeGroeneMApp/1"


class AppModusTest(TestCase):
    def test_in_de_app_geen_zoom(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=APP)
        self.assertContains(antwoord, 'class="in-app"')
        self.assertContains(antwoord, "user-scalable=no")

    def test_in_de_browser_wel_zoom(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT="Mozilla/5.0 (iPhone) Safari/605.1")
        self.assertNotContains(antwoord, "user-scalable=no")
        self.assertNotContains(antwoord, 'class="in-app"')
