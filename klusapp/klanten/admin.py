from django.contrib import admin

from .models import Klant


@admin.register(Klant)
class KlantAdmin(admin.ModelAdmin):
    list_display = ["naam", "contactpersoon", "email", "telefoon", "plaats"]
    search_fields = ["naam", "contactpersoon", "email", "telefoon", "plaats"]
