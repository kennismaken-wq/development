from django.urls import path

from . import views

urlpatterns = [
    path("klanten/", views.klanten, name="klanten"),
    path("klanten/nieuw/", views.klant_nieuw, name="klant_nieuw"),
    path("klanten/<int:pk>/", views.klant_detail, name="klant_detail"),
    path("klanten/<int:pk>/bewerken/", views.klant_bewerken, name="klant_bewerken"),
    path("klanten/<int:pk>/verwijderen/", views.klant_verwijderen, name="klant_verwijderen"),
]
