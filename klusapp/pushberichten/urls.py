from django.urls import path

from . import views

urlpatterns = [
    path("push/sleutel/", views.sleutel, name="push_sleutel"),
    path("push/aanmelden/", views.aanmelden, name="push_aanmelden"),
]
