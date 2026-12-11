from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Medewerker, Meekijkmoment


@admin.register(Medewerker)
class MedewerkerAdmin(UserAdmin):
    list_display = ["naam", "username", "rol", "functie", "is_active"]
    list_filter = ["rol", "is_active"]
    fieldsets = UserAdmin.fieldsets + (
        ("Klusapp", {"fields": ("rol", "mag_meekijken", "functie", "telefoon", "kleur", "in_dienst_sinds", "uit_dienst_sinds")}),
    )
    add_fieldsets = UserAdmin.add_fieldsets + (
        ("Klusapp", {"fields": ("first_name", "last_name", "rol")}),
    )


@admin.register(Meekijkmoment)
class MeekijkmomentAdmin(admin.ModelAdmin):
    list_display = ["eigenaar", "medewerker", "begonnen", "gestopt"]
    list_filter = ["eigenaar"]

    # Een logboek: alleen lezen.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
