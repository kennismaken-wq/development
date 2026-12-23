from django.urls import path

from . import views

urlpatterns = [
    path("klussen/<int:klus_pk>/delen/", views.kiezen, name="publicatie_nieuw"),
    path("delen/", views.overzicht, name="publicaties"),
    path("delen/nieuw/", views.kiezen, name="publicatie_nieuw_los"),
    path("delen/foto/", views.vanaf_foto, name="publicatie_vanaf_foto"),
    path("delen/<int:pk>/", views.publicatie, name="publicatie"),
    path("delen/<int:pk>/fotos/", views.fotos_wijzigen, name="publicatie_fotos"),
    path("delen/<int:pk>/opslaan/", views.opslaan, name="publicatie_opslaan"),
    path("delen/<int:pk>/intrekken/", views.intrekken, name="publicatie_intrekken"),
    path("delen/<int:pk>/verwijderen/", views.verwijderen, name="publicatie_verwijderen"),
    path("delen/<int:pk>/beeld/<int:foto_pk>.jpg", views.beeld, name="publicatie_beeld"),
    path("delen/<int:pk>/reel.mp4", views.reel_bestand, name="publicatie_reel"),
    path("delen/<int:pk>/reel-stand/", views.reel_stand, name="publicatie_reel_stand"),
    path("delen/<int:pk>/download/", views.download, name="publicatie_download"),
    # Openbaar, voor de klant: zonder inloggen, met een niet te raden sleutel.
    path("dossier/<str:sleutel>/", views.dossier, name="dossier"),
    path("dossier/<str:sleutel>/foto/<int:foto_pk>.jpg", views.dossier_foto, name="dossier_foto"),
    path("dossier/<str:sleutel>/video.mp4", views.dossier_video, name="dossier_video"),
    path("dossier/<str:sleutel>/download/", views.dossier_download, name="dossier_download"),
]
