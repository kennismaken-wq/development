from django.contrib import admin

from .models import Publicatie


@admin.register(Publicatie)
class PublicatieAdmin(admin.ModelAdmin):
    list_display = ("klus", "soort", "titel", "akkoord_op", "reel_stand", "gemaakt_op")
    list_filter = ("soort",)
    readonly_fields = ("sleutel",)
