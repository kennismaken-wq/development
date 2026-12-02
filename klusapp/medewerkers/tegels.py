"""Welke onderdelen een gebruiker ziet en waar ze naartoe wijzen.

Gedeeld tussen het (verdwenen) tegel-grid en de navigatie-zijbalk — één
bron, zodat rol-gebaseerde zichtbaarheid maar op één plek hoeft te kloppen.
Zie ook de context processor in context_processors.py, die dit voor elke
pagina beschikbaar maakt, niet alleen het startscherm.
"""

from django.urls import reverse

# Loondossier heeft twee ingangen. Op Android staat in hun assetlinks.json
# dat de app elk adres van mijn.loondossier.nl mag afvangen, dus daar opent
# de app vanzelf als hij geinstalleerd is. Op een iPhone geldt dat maar voor
# een pad: /open-app/. Wie dat pad opent zonder de app te hebben, komt op een
# foutpagina, en of de app er staat kan iOS ons niet vertellen. Daarom vragen
# we het daar een keer en onthouden we het antwoord op het toestel zelf.
LOONDOSSIER_WEB = "https://mijn.loondossier.nl/Aanmelden"

# Elk onderdeel heeft zijn definitieve url_naam, ook als het scherm nog niet
# bestaat — die namen staan geregistreerd in config/urls.py. Een tegel met
# "in_aanbouw" wordt gedimd en niet-klikbaar getoond. Is jouw scherm af, haal
# dan alléén die vlag hier weg en verplaats de route uit config/urls.py naar je
# eigen urls.py. Zo hoeft niemand anders deze lijst aan te raken.
#
# "icoon" wijst naar een sleutel in pictogrammen.PICTOGRAMMEN — de zijbalk
# tekent daarmee een lijnicoon i.p.v. een los teken.
#
# TEGELS zijn de vaste iconen in de navigatiebalk zelf: zes voor iedereen
# (Start staat los in basis.html, dus hier vijf) plus Aanwezigheid als extra
# voor de eigenaar, die dat scherm dagelijks gebruikt. Loonstrook staat sinds
# 29-09-2026 op verzoek van Thijmen ook in de balk. Alles wat
# minder vaak nodig is staat in PROFIEL_TEGELS, bereikbaar via die vijfde
# tegel "Mijn profiel" — zo blijft de balk kort in plaats van dat hij vol
# loopt met elk scherm dat er ooit bijkomt.
TEGELS = [
    {"titel": "Uren schrijven", "icoon": "uren", "url_naam": "mijn_uren", "rollen": ["medewerker", "eigenaar"]},
    {"titel": "Klussen", "icoon": "klussen", "url_naam": "klussen", "rollen": ["medewerker", "eigenaar"]},
    {"titel": "Galerij", "icoon": "fotos", "url_naam": "fotos", "rollen": ["medewerker", "eigenaar"]},
    {"titel": "Aanwezigheid", "icoon": "aanwezigheid", "url_naam": "aanwezigheid", "rollen": ["eigenaar"]},
    # Sinds 01-10-2026 ook voor de medewerker, maar dan alleen zijn eigen
    # dagen en zonder klussen (uren.views.mijn_aanwezigheid).
    {"titel": "Aanwezigheid", "icoon": "aanwezigheid", "url_naam": "mijn_aanwezigheid", "rollen": ["medewerker"]},
    # Opent in een nieuw tabblad: het gaat door naar Loondossier, en zo blijft
    # de klusapp open staan.
    {"titel": "Loonstrook", "icoon": "loonstrook", "url_naam": "loonstrook", "rollen": ["medewerker", "eigenaar"], "nieuw_tabblad": True},
    {"titel": "Mijn profiel", "icoon": "profiel", "url_naam": "mijn_profiel", "rollen": ["medewerker", "eigenaar"]},
]

# Schermen die niet in de navigatiebalk passen maar wel bereikbaar moeten
# blijven — getoond als knoppenlijst op het profielscherm (templates/profiel.html).
PROFIEL_TEGELS = [
    # Het klantbestand (fase 2): contactgegevens per klant, met zijn klussen.
    {"titel": "Klanten", "icoon": "klanten", "url_naam": "klanten", "rollen": ["eigenaar"]},
    # Statistieken (fase 2): het jaar in cijfers, alleen voor de eigenaar.
    {"titel": "Cijfers", "icoon": "cijfers", "url_naam": "cijfers", "rollen": ["eigenaar"]},
    {"titel": "Urenexport", "icoon": "export", "url_naam": "urenexport", "rollen": ["eigenaar"]},
    # Niet in de balk: je mensen beheer je af en toe, niet dagelijks.
    {"titel": "Medewerkers", "icoon": "medewerkers", "url_naam": "medewerkers", "rollen": ["eigenaar"]},
    # Geen tegel voor /beheer/ (sinds 29-09-2026): het Django-beheerscherm is
    # voor HandigerAI, niet voor Maarten. Het adres werkt nog wel; zie de
    # opmerking bij Medewerker.save().
]

# Het weekoverzicht (url_naam "planbord") is op 17-09-2026 op verzoek van Thijmen
# uit de navigatie gehaald
# om de balk tot vijf iconen te beperken (later apart te bespreken waar het
# terugkomt). De route en view (uren.views.planbord, url_naam "planbord")
# bestaan nog gewoon; alleen de link ernaartoe ontbreekt bewust.


def _zichtbaar(lijst, user):
    """De tegels uit `lijst` die deze gebruiker mag zien, met opgeloste url en
    gedimde/niet-klikbare status voor onderdelen die nog gebouwd worden."""
    rol = user.rol
    tegels = []
    for tegel in lijst:
        if rol not in tegel["rollen"]:
            continue
        tegel = dict(tegel)
        if "url_naam" in tegel:
            tegel["url"] = reverse(tegel["url_naam"])
        # Een scherm dat nog gebouwd wordt tonen we gedimd en niet-klikbaar:
        # de tegel bestaat al zodat de navigatie niet elke week verspringt,
        # maar erop tikken levert niets op.
        if tegel.get("in_aanbouw"):
            tegel["url"] = None
        # het loonstrookportaal is een andere site; die opent in een eigen
        # tabblad zodat je je uren niet kwijtraakt
        tegel["extern"] = str(tegel.get("url") or "").startswith("http") or tegel.get("nieuw_tabblad", False)
        tegels.append(tegel)
    return tegels


def zichtbare_tegels(user):
    return _zichtbaar(TEGELS, user)


def zichtbare_profieltegels(user):
    return _zichtbaar(PROFIEL_TEGELS, user)
