"""Van klusfoto's beelden voor social media maken: de foto over het hele beeld,
met groot de kop, een dun lijntje, de tekst en onderin de naam. Raakt de
database niet aan."""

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

KOP, TEKST = "Montserrat-Bold.ttf", "Montserrat-Medium.ttf"
NAAM = "De Groene M"
RAND = 72
# Waar de kop begint en waar de naam ophoudt. Bovenin en onderin een reel
# staan de naam, tekst en knoppen van Instagram.
BOVEN = {POST: 84, REEL: 260}
ONDER = {POST: 1350 - 72, REEL: 1530}
# Wit moet leesbaar blijven: waar tekst staat, wordt de foto zoveel donkerder
# dat hij hooguit zo licht is (0-255). Een foto die al donker is, blijft zo.
HOOGSTENS = 105
DONKER = (12, 15, 13)  # neutraal, geen kleurzweem
PIXELS_PER_BEELD = 2  # zo langzaam schuift een foto in de reel


@lru_cache(maxsize=32)
def _font(naam, grootte):
    return ImageFont.truetype(str(settings.BASE_DIR / "static" / "fonts" / naam), grootte)


@lru_cache(maxsize=1)
def _logo():
    with Image.open(settings.BASE_DIR / "static" / "img" / "logo-de-groene-m-licht.png") as logo:
        logo = logo.convert("RGBA")
        logo = logo.crop(logo.getbbox())
        logo.thumbnail((104, 104), Image.LANCZOS)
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


def _mooi_verdeeld(tekst, font, breedte, maximum):
    """Regels van ongeveer gelijke lengte, zodat er geen los woord onder hangt."""
    regels = _regels(tekst, font, breedte, maximum)
    if len(regels) > 1 and not regels[-1].endswith("…"):
        for smaller in range(int(breedte * 0.5), int(breedte), 16):
            if max(map(font.getlength, tekst.split())) > smaller:
                continue
            proef = _regels(tekst, font, smaller, maximum + 1)
            if len(proef) == len(regels):
                return proef
    return regels


def _onderwerp(foto):
    """Waar het meeste te zien is, als (x, y) van 0 tot 1. Een liggende foto
    verliest veel als hij staand wordt; zo blijft het onderwerp erop."""
    klein = foto.convert("L")
    klein.thumbnail((160, 160))
    randen = klein.filter(ImageFilter.GaussianBlur(1)).filter(ImageFilter.FIND_EDGES)
    randen = randen.crop((3, 3, randen.width - 3, randen.height - 3))

    def midden(strook):
        lengte = len(strook)
        # Het midden telt zwaarder: daar mikt iemand meestal op.
        gewicht = [w * (1.25 - abs((i + 0.5) / lengte - 0.5)) for i, w in enumerate(strook)]
        return sum((i + 0.5) / lengte * w for i, w in enumerate(gewicht)) / (sum(gewicht) or 1) if any(gewicht) else 0.5

    return (
        midden(list(randen.resize((randen.width, 1), Image.BOX).tobytes())),
        midden(list(randen.resize((1, randen.height), Image.BOX).tobytes())),
    )


def _vullend(pad, maat):
    """De foto over het hele beeld, iets rustiger van kleur."""
    with Image.open(pad) as geopend:
        foto = geopend.convert("RGB")
    schaal = max(maat[0] / foto.width, maat[1] / foto.height)
    x, y = _onderwerp(foto)
    breed, hoog = maat[0] / schaal, maat[1] / schaal
    links = min(max(0, x * foto.width - breed / 2), foto.width - breed)
    boven = min(max(0, y * foto.height - hoog / 2), foto.height - hoog)
    foto = foto.resize(maat, Image.LANCZOS, box=(links, boven, links + breed, boven + hoog))
    return ImageEnhance.Contrast(ImageEnhance.Color(foto).enhance(0.86)).enhance(1.04)


def _nodig(foto, boven, onder):
    """Hoeveel donkerder (0-1) deze strook moet om wit leesbaar te houden."""
    strook = foto.crop((0, max(0, int(boven)), foto.width, min(foto.height, int(onder)))).convert("L").resize((48, 24), Image.BOX)
    licht = sorted(strook.tobytes())[int(48 * 24 * 0.9)]
    return min(0.72, max(0.0, (licht - HOOGSTENS) / max(1, licht - DONKER[1])))


def _regelsets(kop, tekst, breedte, hoogte):
    """((kopregels, font, regelhoogte), (tekstregels, font, regelhoogte)), zo
    groot als er past."""
    lengte = len(kop)
    groot = 176 if lengte <= 8 else 118 if lengte <= 26 else 88 if lengte <= 60 else 68
    for schaal in (1, 0.86, 0.74, 0.62, 0.52):
        kopfont, tekstfont = _font(KOP, round(groot * schaal)), _font(TEKST, round(44 * max(schaal, 0.7)))
        koppen = _mooi_verdeeld(kop, kopfont, breedte, 6) if kop else []
        regels = _mooi_verdeeld(tekst, tekstfont, breedte * 0.86, 5) if tekst else []
        koph, teksth = round(kopfont.size * 1.08), round(tekstfont.size * 1.36)
        heel = not any(regel.endswith("…") for regel in koppen[-1:] + regels[-1:])
        # Een lang woord wordt liever kleiner dan afgebroken.
        heel = heel and all(kopfont.getlength(woord) <= breedte for woord in kop.split())
        if heel and len(koppen) * koph + len(regels) * teksth + 80 <= hoogte:
            break
    return (koppen, kopfont, koph), (regels, tekstfont, teksth)


def _opmaak(foto, maat, label="", tekst="", titel=""):
    """Alles wat over de foto heen komt, als doorzichtige laag."""
    breedte, hoogte = maat
    tekst, titel = zonder_emoji(tekst), zonder_emoji(titel)
    # Eén ding staat groot: de titel, anders Voor of Na, anders de tekst zelf.
    kop = titel or label or tekst
    klein = ". ".join(deel for deel in (label if titel else "", tekst if kop != tekst else "") if deel)
    top, bodem = BOVEN[maat], ONDER[maat]
    logo = _logo()
    streep = bodem - logo.height - 34
    (koppen, kopfont, koph), (regels, tekstfont, teksth) = _regelsets(kop, klein, breedte - 2 * RAND, (streep - top) * 0.72)

    # Eerst de schaduw over de hele foto: het sterkst achter de tekst, en
    # daartussen loopt hij weg zonder dat je een rand ziet.
    eind = top + len(koppen) * koph + len(regels) * teksth + (60 if regels else 0)
    boven = _nodig(foto, top, eind) if kop else 0.0
    onder = _nodig(foto, streep, bodem)
    sterkte = Image.new("L", (1, hoogte))
    for y in range(hoogte):
        weg_boven = min(1, max(0, (y - eind) / 420))
        weg_onder = min(1, max(0, (streep - y) / 420))
        zacht = lambda deel: 1 - deel * deel * (3 - 2 * deel)
        sterkte.putpixel((0, y), round(255 * max(0.1, boven * zacht(weg_boven), onder * zacht(weg_onder))))
    laag = Image.new("RGBA", maat, DONKER + (0,))
    laag.putalpha(sterkte.resize(maat))

    schrift = Image.new("RGBA", maat, (255, 255, 255, 0))
    teken = ImageDraw.Draw(schrift)
    y = top
    for regel in koppen:
        # Grote letters beginnen iets naar rechts; zo staan ze recht boven de lijn.
        teken.text((RAND - kopfont.getbbox(regel)[0], y + koph), regel, font=kopfont, fill="white", anchor="ls")
        y += koph
    if regels:
        y += round(kopfont.size * 0.2) + 16
        teken.rectangle((RAND, y, RAND + max(300, min(breedte - 2 * RAND, max(map(kopfont.getlength, koppen)))), y + 2), fill="white")
        y += 30
        for regel in regels:
            teken.text((RAND, y), regel, font=tekstfont, fill="white")
            y += teksth

    teken.rectangle((RAND, streep, breedte - RAND, streep + 2), fill="white")
    midden = bodem - logo.height // 2
    teken.text((RAND, midden), NAAM, font=_font(KOP, 46), fill="white", anchor="lm")
    schrift.alpha_composite(logo, (breedte - RAND - logo.width, bodem - logo.height))
    laag.alpha_composite(schrift)
    return laag


def maak_beeld(pad, maat=POST, label="", tekst="", titel=""):
    """Eén beeld als RGB-afbeelding."""
    foto = _vullend(pad, maat)
    laag = _opmaak(foto, maat, label, tekst, titel)
    foto.paste(laag, (0, 0), laag)
    return foto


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
            # De foto is iets breder dan het beeld en schuift eronderdoor; de
            # tekst staat stil. Om en om naar links en naar rechts.
            pad, ruimte = dia["pad"], round(SECONDEN_PER_FOTO * BEELDEN_PER_SECONDE) * PIXELS_PER_BEELD
            foto = _vullend(pad, (REEL[0] + ruimte, REEL[1]))
            laag = _opmaak(foto, REEL, **{naam: waarde for naam, waarde in dia.items() if naam != "pad"})
            foto_pad, laag_pad = Path(map_naam) / f"{nummer:03}.jpg", Path(map_naam) / f"{nummer:03}.png"
            foto.save(foto_pad, quality=93)
            laag.save(laag_pad, compress_level=1)
            for bestand in (foto_pad, laag_pad):
                invoer += ["-i", str(bestand)]
            stap_x = f"n*{PIXELS_PER_BEELD}"
            x = f"min({stap_x},{ruimte})" if nummer % 2 == 0 else f"max({ruimte}-{stap_x},0)"
            # Eén keer inlezen en dan herhalen; elk beeld opnieuw uitpakken
            # maakt de reel een paar keer zo traag.
            herhaal = f"loop=-1:1:0,setpts=N/{BEELDEN_PER_SECONDE}/TB,trim=duration={SECONDEN_PER_FOTO}"
            filters.append(
                f"[{2 * nummer}:v]scale=in_range=pc:out_range=tv,format=yuv420p,{herhaal},crop={REEL[0]}:{REEL[1]}:'{x}':0[f{nummer}];"
                f"[{2 * nummer + 1}:v]format=yuva420p,{herhaal}[l{nummer}];"
                f"[f{nummer}][l{nummer}]overlay=format=yuv420,fps={BEELDEN_PER_SECONDE},format=yuv420p,setsar=1,settb=AVTB[v{nummer}]"
            )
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
            "-filter_complex", ";".join(filters), "-map", f"[{laatste}]", "-map", f"{2 * len(dias)}:a",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p", "-color_range", "tv",
            "-r", str(BEELDEN_PER_SECONDE), "-c:a", "aac", "-t", f"{duur:.2f}",
            # Twee kernen: de site moet ondertussen gewoon doorlopen.
            "-threads", "2", "-filter_complex_threads", "1", "-movflags", "+faststart", str(doel),
        ]
        subprocess.run(opdracht, check=True, capture_output=True, timeout=540)
