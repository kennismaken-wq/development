"""In de app uit de stores gedraagt de site zich als een app: geen
knijpzoom, vloeiende paginawissels. In de browser blijft zoomen kunnen
(toegankelijkheid). Het inlogscherm is in de app en de browser dat van De
Groene M: het is zijn app."""
from django.test import TestCase
from django.urls import reverse

APP = "Mozilla/5.0 (iPhone) AppleWebKit/605.1.15 DeGroeneMApp/1"
BROWSER = "Mozilla/5.0 (iPhone) Safari/605.1"


class AppModusTest(TestCase):
    def test_in_de_app_geen_zoom_wel_overgangen(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=APP)
        self.assertContains(antwoord, 'class="in-app"')
        self.assertContains(antwoord, "user-scalable=no")
        self.assertContains(antwoord, "@view-transition")

    def test_in_de_app_inlogscherm_van_de_groene_m(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=APP)
        self.assertContains(antwoord, 'class="merk" src="/static/img/logo-de-groene-m-licht')
        self.assertContains(antwoord, "<h1>De Groene M</h1>")

    def test_in_de_browser_wel_zoom(self):
        antwoord = self.client.get(reverse("inloggen"), HTTP_USER_AGENT=BROWSER)
        self.assertNotContains(antwoord, "user-scalable=no")
        self.assertNotContains(antwoord, 'class="in-app"')
        self.assertNotContains(antwoord, "@view-transition")
