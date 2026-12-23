"""Van klusfoto's beelden voor social media maken: op maat, met label, tekst en
het logo. Raakt de database niet aan."""

import subprocess
import tempfile
import unicodedata
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

POST = (1080, 1350)  # 4:5, het staande formaat van een Instagram-post
REEL = (1080, 1920)  # 9:16, ook voor een story

SECONDEN_PER_FOTO = 3.0
OVERGANG = 0.6
BEELDEN_PER_SECONDE = 25

GROEN = (149, 191, 29)
INKT = (29, 29, 27)
# De gloed onder de tekst loopt van donkergroen naar bijna zwart.
GLOED_GROEN = (84, 122, 14)
GLOED_ZWART = (12, 22, 5)
GLOED = 420  # zoveel hoger dan de tekst begint hij
RAND = 64
# Onderin een reel staan de naam, tekst en knoppen van Instagram.
ONDER = {POST: 64, REEL: 380}
BOVEN = {POST: 64, REEL: 230}


@lru_cache(maxsize=32)
def _font(naam, grootte):
    return ImageFont.truetype(str(settings.BASE_DIR / "static" / "fonts" / naam), grootte)


@lru_cache(maxsize=1)
def _logo():
    with Image.open(settings.BASE_DIR / "static" / "img" / "logo-de-groene-m-licht.png") as logo:
        logo = logo.convert("RGBA")
        logo.thumbnail((150, 150), Image.LANCZOS)
        return logo


def zonder_emoji(tekst):
    """De lettertypen hebben geen emoji; die zouden als leeg blokje op de foto
    komen. In de tekst bij de post blijven ze gewoon staan."""
    schoon = "".join(
        t for t in tekst
        if ord(t) < 0x1F000 and unicodedata.category(t) not in ("So", "Cs", "Co", "Cn")
        and t not in "\u200d\ufe0e\ufe0f"
    )
    return " ".join(schoon.split())


def _regels(tekst, font, breedte, maximum):
    regels = [""]
    for woord in tekst.split():
        # Een woord dat zelf te breed is, wordt afgebroken.
        while font.getlength(woord) > breedte:
            knip = len(woord)
            while knip > 1 and font.getlength(woord[:knip]) > breedte:
                knip -= 1
            regels.append(woord[:knip])
            woord = woord[knip:]
        proef = f"{regels[-1]} {woord}".strip()
        if font.getlength(proef) <= breedte:
            regels[-1] = proef
        else:
            regels.append(woord)
    regels = [regel for regel in regels if regel]
    if len(regels) > maximum:
        regels = regels[:maximum]
        while regels[-1] and font.getlength(regels[-1] + "…") > breedte:
            regels[-1] = regels[-1][:-1]
        regels[-1] += "…"
    return regels


def _op_maat(foto, maat):
    """Vullend als er weinig af hoeft; anders de hele foto op een vage
    achtergrond, zodat een liggende tuin niet tot een strook wordt gesneden."""
    vullend = ImageOps.fit(foto, maat, Image.LANCZOS)
    verhouding = (foto.width / foto.height) / (maat[0] / maat[1])
    if 0.72 <= verhouding <= 1.39:
        return vullend
    klein = vullend.resize((maat[0] // 8, maat[1] // 8)).filter(ImageFilter.GaussianBlur(7))
    achtergrond = ImageEnhance.Brightness(klein.resize(maat, Image.BICUBIC)).enhance(0.5)
    passend = ImageOps.contain(foto, maat, Image.LANCZOS)
    achtergrond.paste(passend, ((maat[0] - passend.width) // 2, (maat[1] - passend.height) // 2))
    return achtergrond


def _gloed(breedte, hoogte, tekst_vanaf):
    """(kleur, masker): bovenaan onzichtbaar, op volle sterkte vanaf de tekst."""
    kleur, masker = Image.new("RGB", (1, hoogte)), Image.new("L", (1, hoogte))
    for y in range(hoogte):
        deel = min(1, y / max(1, tekst_vanaf))
        zacht = deel * deel * (3 - 2 * deel)  # geen zichtbare rand
        masker.putpixel((0, y), round(255 * 0.88 * zacht))
        kleur.putpixel((0, y), tuple(round(g + (z - g) * zacht**2) for g, z in zip(GLOED_GROEN, GLOED_ZWART)))
    return kleur.resize((breedte, hoogte)), masker.resize((breedte, hoogte))


def maak_beeld(pad, maat=POST, label="", tekst="", titel=""):
    """Eén beeld als RGB-afbeelding."""
    with Image.open(pad) as geopend:
        beeld = _op_maat(geopend.convert("RGB"), maat)
    breedte, hoogte = maat
    tekst, titel = zonder_emoji(tekst), zonder_emoji(titel)

    blokken = []
    if titel:
        font = _font("Fraunces-600.woff2", 84)
        blokken += [(regel, font, 98) for regel in _regels(titel, font, breedte - 2 * RAND, 3)]
    if tekst:
        font = _font("Inter-400.woff2", 46)
        blokken += [(regel, font, 62) for regel in _regels(tekst, font, breedte - 2 * RAND, 4)]

    if blokken:
        # Een groen-zwarte gloed van onderen, anders valt wit weg tegen lucht.
        begin = hoogte - ONDER[maat] - sum(h for _, _, h in blokken)
        top = max(0, begin - GLOED)
        kleur, masker = _gloed(breedte, hoogte - top, begin - top)
        beeld.paste(kleur, (0, top), masker)
        teken = ImageDraw.Draw(beeld)
        y = begin
        for regel, font, regelhoogte in blokken:
            teken.text((RAND, y), regel, font=font, fill="white")
            y += regelhoogte

    teken = ImageDraw.Draw(beeld)
    if label:
        font = _font("Inter-400.woff2", 44)
        woord = label.upper()
        x, y = RAND, BOVEN[maat]
        teken.rounded_rectangle((x, y, x + font.getlength(woord) + 64, y + 84), 42, fill=GROEN)
        teken.text((x + 32, y + 42), woord, font=font, fill=INKT, anchor="lm", stroke_width=1, stroke_fill=INKT)

    logo = _logo()
    plek = (breedte - RAND - logo.width, BOVEN[maat])
    schaduw = Image.new("L", beeld.size, 0)
    schaduw.paste(logo.getchannel("A").point(lambda w: int(w * 0.55)), plek)
    beeld.paste(INKT, (0, 0), schaduw.filter(ImageFilter.GaussianBlur(9)))
    beeld.paste(logo, plek, logo)
    return beeld


def als_jpeg(beeld):
    buffer = BytesIO()
    beeld.save(buffer, format="JPEG", quality=90)
    return buffer.getvalue()


def maak_reel(dias, doel):
    """Schrijf een mp4 met de dia's (argumenten voor maak_beeld) naar `doel`."""
    # Pas hier: alleen het losse proces dat de reel maakt heeft dit nodig.
    import imageio_ffmpeg

    with tempfile.TemporaryDirectory() as map_naam:
        invoer, filters = [], []
        for nummer, dia in enumerate(dias):
            bestand = Path(map_naam) / f"{nummer:03}.jpg"
            maak_beeld(maat=REEL, **dia).save(bestand, quality=93)
            invoer += ["-loop", "1", "-framerate", str(BEELDEN_PER_SECONDE), "-t", str(SECONDEN_PER_FOTO), "-i", str(bestand)]
            filters.append(f"[{nummer}:v]scale=in_range=pc:out_range=tv,format=yuv420p,setsar=1,settb=AVTB[v{nummer}]")
        laatste = "v0"
        stap = SECONDEN_PER_FOTO - OVERGANG
        for nummer in range(1, len(dias)):
            filters.append(
                f"[{laatste}][v{nummer}]xfade=transition=fade:duration={OVERGANG}:offset={stap * nummer:.2f}[x{nummer}]"
            )
            laatste = f"x{nummer}"
        duur = stap * (len(dias) - 1) + SECONDEN_PER_FOTO
        opdracht = [
            imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", *invoer,
            # Een stil geluidsspoor: sommige apps weigeren een video zonder.
            "-f", "lavfi", "-t", f"{duur:.2f}", "-i", "anullsrc=r=44100:cl=stereo",
            "-filter_complex", ";".join(filters), "-map", f"[{laatste}]", "-map", f"{len(dias)}:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-color_range", "tv",
            "-r", str(BEELDEN_PER_SECONDE), "-c:a", "aac", "-t", f"{duur:.2f}",
            # Twee kernen: de site moet ondertussen gewoon doorlopen.
            "-threads", "2", "-filter_complex_threads", "1", "-movflags", "+faststart", str(doel),
        ]
        subprocess.run(opdracht, check=True, capture_output=True, timeout=540)
