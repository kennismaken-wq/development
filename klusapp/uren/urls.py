from django.urls import path

from . import views

urlpatterns = [
    path("uren/", views.mijn_uren, name="mijn_uren"),
    path("uren/nieuw/", views.uurblok_nieuw, name="uurblok_nieuw"),
    path("uren/<int:pk>/", views.uurblok_detail, name="uurblok_detail"),
    path("uren/<int:pk>/paneel/", views.uurblok_detail_paneel, name="uurblok_detail_paneel"),
    path("uren/<int:pk>/bewerken/", views.uurblok_bewerken, name="uurblok_bewerken"),
    path("uren/<int:pk>/verwijderen/", views.uurblok_verwijderen, name="uurblok_verwijderen"),
    path("uren/pauze/nieuw/", views.pauze_nieuw, name="pauze_nieuw"),
    path("uren/pauze/<int:pk>/", views.pauze_bewerken, name="pauze_bewerken"),
    path("uren/pauze/<int:pk>/verwijderen/", views.pauze_verwijderen, name="pauze_verwijderen"),
    path("aanwezigheid/", views.aanwezigheid, name="aanwezigheid"),
    path("mijn-aanwezigheid/", views.mijn_aanwezigheid, name="mijn_aanwezigheid"),
    path("planbord/", views.planbord, name="planbord"),
    path("export/", views.urenexport, name="urenexport"),
    path("cijfers/", views.cijfers, name="cijfers"),
]
