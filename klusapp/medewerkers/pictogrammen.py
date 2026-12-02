"""Lijniconen voor de navigatie-zijbalk.

Zelfde tekenstijl als de knoppen die net bij de fotodropbox zijn toegevoegd
(zie templates/klussen/_fotoraster.html): 24x24 viewBox, stroke="currentColor",
stroke-width 1.8, ronde lijnuiteinden. Hier alleen de binnenkant van de
<svg> — de buitenkant staat één keer in templates/_icoon.html.

Handgeschreven, statische strings zonder gebruikersinvoer — veilig om als
mark_safe in een template te zetten (zie templatetags/pictogrammen.py).
"""

PICTOGRAMMEN = {
    "start": (
        '<path d="M4 11.5L12 4l8 7.5"/>'
        '<path d="M6 10v9a1 1 0 0 0 1 1h3v-5h4v5h3a1 1 0 0 0 1-1v-9"/>'
    ),
    "uren": (
        '<circle cx="12" cy="12" r="9"/>'
        '<line x1="12" y1="12" x2="12" y2="7"/>'
        '<line x1="12" y1="12" x2="15.5" y2="14"/>'
    ),
    "klussen": (
        '<rect x="3" y="7" width="18" height="12" rx="2"/>'
        '<path d="M8 7V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'
        '<line x1="3" y1="12" x2="21" y2="12"/>'
    ),
    "overzicht": (
        '<line x1="4" y1="6" x2="20" y2="6"/>'
        '<line x1="4" y1="12" x2="16" y2="12"/>'
        '<line x1="4" y1="18" x2="12" y2="18"/>'
    ),
    "planbord": (
        '<rect x="3" y="4" width="5" height="16" rx="1.5"/>'
        '<rect x="9.5" y="4" width="5" height="10" rx="1.5"/>'
        '<rect x="16" y="4" width="5" height="13" rx="1.5"/>'
    ),
    "export": (
        '<line x1="5" y1="20" x2="5" y2="10"/>'
        '<line x1="12" y1="20" x2="12" y2="4"/>'
        '<line x1="19" y1="20" x2="19" y2="14"/>'
        '<line x1="3" y1="20" x2="21" y2="20"/>'
    ),
    "klanten": (
        '<rect x="4" y="3" width="16" height="18" rx="2"/>'
        '<circle cx="12" cy="10" r="2.5"/>'
        '<path d="M8 17c.6-2 2.1-3 4-3s3.4 1 4 3"/>'
    ),
    "cijfers": (
        '<path d="M4 19V5"/>'
        '<path d="M4 19h16"/>'
        '<polyline points="7 15 11 10 14 13 19 7"/>'
    ),
    "aanwezigheid": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M8 12.5l2.5 2.5L16 9.5"/>'
    ),
    "pen": (
        '<path d="M4 20h4l10-10a2.1 2.1 0 0 0-3-3L5 17v3z"/>'
        '<line x1="13.5" y1="6.5" x2="17.5" y2="10.5"/>'
    ),
    "medewerkers": (
        '<circle cx="9" cy="8" r="3.2"/>'
        '<path d="M3.5 19.5c0-3 2.5-5 5.5-5s5.5 2 5.5 5"/>'
        '<path d="M16 5.5a3 3 0 0 1 0 5.6"/>'
        '<path d="M17.5 14.8c1.9.5 3.2 2.2 3.2 4.7"/>'
    ),
    "fotos": (
        '<rect x="3" y="4" width="18" height="16" rx="2.5"/>'
        '<circle cx="8.5" cy="9.5" r="1.7"/>'
        '<path d="M4 17l5-5 3 3 3-3.5 5 5.5"/>'
    ),
    # een map: foto's en documenten samen, op het klusdossier
    "bestanden": (
        '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'
    ),
    # zelfde tekening als het documentpictogram in _documentenlijst.html
    "documenten": (
        '<path d="M7 3h7l4 4v13a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z"/>'
        '<path d="M14 3v4h4"/>'
    ),
    # een lampje: de ideeënbus
    "idee": (
        '<path d="M9 18h6"/>'
        '<path d="M10 21h4"/>'
        '<path d="M12 3a6 6 0 0 0-3.6 10.8c.6.5 1 1.2 1 2V16h5.2v-.2c0-.8.4-1.5 1-2A6 6 0 0 0 12 3z"/>'
    ),
    "spel": (
        '<rect x="3" y="8" width="18" height="10" rx="5"/>'
        '<line x1="7" y1="11.5" x2="7" y2="14.5"/>'
        '<line x1="5.5" y1="13" x2="8.5" y2="13"/>'
        '<circle cx="15" cy="14.5" r=".6"/>'
        '<circle cx="17.5" cy="11.5" r=".6"/>'
    ),
    "loonstrook": (
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="M15 8.7c-.7-.6-1.6-1-2.7-1-2.2 0-4 1.9-4 4.3s1.8 4.3 4 4.3c1.1 0 2-.4 2.7-1"/>'
        '<line x1="7.5" y1="11" x2="13.5" y2="11"/>'
        '<line x1="7.5" y1="13.3" x2="13.5" y2="13.3"/>'
    ),
    "profiel": (
        '<circle cx="12" cy="8.3" r="3.3"/>'
        '<path d="M5 20c0-3.9 3.1-7 7-7s7 3.1 7 7"/>'
    ),
    "meer": (
        '<circle cx="6" cy="12" r="1.6"/>'
        '<circle cx="12" cy="12" r="1.6"/>'
        '<circle cx="18" cy="12" r="1.6"/>'
    ),
}
