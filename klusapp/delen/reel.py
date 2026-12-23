"""Een reel maken buiten het verzoek om: het duurt al gauw een halve minuut, en
dan zou de pagina op een telefoon afbreken."""

import logging
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files import File
from django.db import transaction
from django.utils import timezone

from . import beelden
from .models import Publicatie

logger = logging.getLogger(__name__)


def dias_van(publicatie):
    """De titel staat alleen op het eerste beeld."""
    return [
        {
            "pad": foto.bijlage.bestand.path,
            "label": foto.get_label_display() if foto.label else "",
            "tekst": foto.tekst,
            "titel": publicatie.titel if nummer == 0 else "",
        }
        for nummer, foto in enumerate(publicatie.fotos.select_related("bijlage"))
    ]


def start(publicatie):
    opdracht = uuid.uuid4().hex
    oud = publicatie.reel.name
    Publicatie.objects.filter(pk=publicatie.pk).update(
        reel="", reel_stand=Publicatie.ReelStand.BEZIG, reel_gestart=timezone.now(), reel_opdracht=opdracht
    )
    if oud:
        transaction.on_commit(lambda: publicatie.reel.storage.delete(oud))
    transaction.on_commit(lambda: _los_proces(publicatie.pk, opdracht))


def _los_proces(pk, opdracht):
    try:
        subprocess.Popen(
            [sys.executable, str(settings.BASE_DIR / "manage.py"), "maak_reel", str(pk), opdracht],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            start_new_session=True,
        )
    except OSError:
        logger.exception("Reel %s: proces start niet", pk)
        _zet(pk, opdracht, reel_stand=Publicatie.ReelStand.MISLUKT)


def _zet(pk, opdracht, **velden):
    """Alleen als dit nog de laatste opdracht is."""
    return Publicatie.objects.filter(pk=pk, reel_opdracht=opdracht).update(**velden)


def maak(pk, opdracht):
    publicatie = Publicatie.objects.filter(pk=pk, reel_opdracht=opdracht).first()
    if publicatie is None:
        return
    try:
        with tempfile.TemporaryDirectory() as map_naam:
            doel = Path(map_naam) / "reel.mp4"
            beelden.maak_reel(dias_van(publicatie), doel)
            with doel.open("rb") as bestand:
                naam = publicatie.reel.storage.save(
                    publicatie.reel.field.generate_filename(publicatie, "reel.mp4"), File(bestand)
                )
    except Exception as fout:
        logger.exception("Reel %s mislukt: %s", pk, getattr(fout, "stderr", b"") or fout)
        _zet(pk, opdracht, reel_stand=Publicatie.ReelStand.MISLUKT)
        return
    if not _zet(pk, opdracht, reel=naam, reel_stand=Publicatie.ReelStand.KLAAR):
        # Tussendoor gewijzigd of verwijderd: deze versie wil niemand meer.
        publicatie.reel.storage.delete(naam)
