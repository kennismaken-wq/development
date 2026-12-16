from django.urls import path

from . import views

urlpatterns = [
    path("team/", views.team, name="team"),
    path("team/<int:pk>/", views.persoon, name="team_persoon"),
    path("team/<int:pk>/geen-uren/", views.geen_uren_nodig, name="team_geen_uren"),
]
