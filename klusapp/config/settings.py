"""
Instellingen voor de klusapp van De Groene M.

Alles wat per omgeving verschilt komt uit environment-variabelen; zie .env.example.
Lokaal draait de app op SQLite, op de VPS op Postgres.
"""

import os
import sys
from pathlib import Path

import dj_database_url
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def env_lijst(naam, standaard=""):
    return [deel.strip() for deel in os.environ.get(naam, standaard).split(",") if deel.strip()]


DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"

# Hulpmiddelen om te testen die bij de klant niet mogen bestaan: als eigenaar
# meekijken als medewerker (medewerkers.views.wissel_naar) en een eigenaar die
# vanzelf in /beheer/ mag (Medewerker.save). Aan op develop, uit op
# degroenem.handigerai.nl, Maartens echte omgeving (docs/DEPLOY.md).
TESTFUNCTIES = os.environ.get("KLUSAPP_TESTFUNCTIES", "1") == "1"

# Het balkje "Zet de klusapp op je beginscherm" op het startscherm
# (static/js/app-installeren.js). Overal standaard uit (Thijmen, 16-12-2026:
# "deze balk mag er even uit"); aan met KLUSAPP_INSTALLEERBALK=1. Mensen
# krijgen de installatielink /installeren/ toegestuurd, en de app blijft
# gewoon installeerbaar (manifest, service worker, iconen).
INSTALLEERBALK = os.environ.get("KLUSAPP_INSTALLEERBALK", "0") == "1"

# Meldingen op de telefoon (pushberichten/), voor de chat per klus. Los van
# TESTFUNCTIES, zodat ze ook op Maartens omgeving aan kunnen: daar
# KLUSAPP_PUSHMELDINGEN=1 in de .env zetten (docs/DEPLOY.md).
PUSHMELDINGEN = os.environ.get("KLUSAPP_PUSHMELDINGEN", "1" if TESTFUNCTIES else "0") == "1"
# Toegangstoken voor de pushdienst van Expo (meldingen naar de app uit de
# stores, zie pushberichten/versturen.py). Alleen nodig als de beveiligde
# modus in het Expo-dashboard aan staat; leeg werkt ook.
EXPO_TOKEN = os.environ.get("KLUSAPP_EXPO_TOKEN", "")

# In productie moet de sleutel uit de omgeving komen; lokaal mag een vaste
# ontwikkelsleutel, zodat je niet elke keer opnieuw hoeft in te loggen.
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "" if not DEBUG else "ontwikkel-sleutel-niet-voor-productie")
if not SECRET_KEY:
    raise RuntimeError("DJANGO_SECRET_KEY ontbreekt. Zet hem in de omgeving van de server.")

ALLOWED_HOSTS = env_lijst("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = env_lijst("DJANGO_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "medewerkers",
    "klussen",
    "uren",
    "pushberichten",
    "spel",
    "koppeling",
    "team",
    "ideeen",
    "klanten",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "pushberichten.middleware.BedrijfOnthoudenMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "medewerkers.context_processors.tegels",
                "medewerkers.context_processors.wissel",
                "pushberichten.context_processors.pushmeldingen",
                "pushberichten.context_processors.in_app",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": dj_database_url.parse(
        os.environ.get("DATABASE_URL", f"sqlite:///{BASE_DIR / 'db.sqlite3'}"),
        conn_max_age=600,
    )
}

# DEBUG staat standaard aan, zodat lokaal geen .env nodig is. Raakt op de server
# de .env kwijt of mist DJANGO_DEBUG=0, dan zou de app met tracebacks in beeld en
# een bekende SECRET_KEY draaien. Een Postgres-database betekent: dit is een
# server. Dan liever niet opstarten.
if DEBUG and DATABASES["default"]["ENGINE"] != "django.db.backends.sqlite3":
    raise RuntimeError("DEBUG staat aan op een server-database. Zet DJANGO_DEBUG=0 in de .env.")

AUTH_USER_MODEL = "medewerkers.Medewerker"

# "Kees" mag inloggen als het account "kees" heet (B11). ModelBackend blijft
# er achter staan: het wisselen van account (medewerkers.views.wissel_naar)
# logt in met die naam, en een sessie onthoudt welke backend dat deed.
AUTHENTICATION_BACKENDS = [
    "medewerkers.inloggen.HoofdletterongevoeligInloggen",
    "django.contrib.auth.backends.ModelBackend",
]

# Wachtwoorden hashen is met opzet traag — dat is precies de bedoeling bij
# inloggen, maar in de testsuite maken we honderden gebruikers aan en daar gaat
# het merendeel van de looptijd in zitten. Tijdens `manage.py test` dus een
# snelle hasher; in de app zelf verandert er niets.
if "test" in sys.argv:
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Uren mogen niet meer dan een jaar terug of een week vooruit (uren/forms.py,
# B6). In de testsuite staat dat uit: daar schrijven tests uren op vaste
# datums als 07-09-2026, die over een jaar anders vanzelf zouden falen. De
# tests voor die grens zetten hem zelf aan met override_settings.
UREN_DATUMGRENS = "test" not in sys.argv

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    # Eigen versie van MinimumLengthValidator: Django 6.1 heeft die melding
    # niet in het Nederlands (zie medewerkers/wachtwoord.py).
    {"NAME": "medewerkers.wachtwoord.MinimaleLengte", "OPTIONS": {"min_length": 8}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LOGIN_URL = "inloggen"
LOGIN_REDIRECT_URL = "start"
LOGOUT_REDIRECT_URL = "inloggen"

# Medewerkers vullen hun uren 's avonds in en willen niet elke dag opnieuw
# inloggen; twee weken sessieduur, verlengd bij elk bezoek.
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SESSION_SAVE_EVERY_REQUEST = True

LANGUAGE_CODE = "nl-nl"
TIME_ZONE = "Europe/Amsterdam"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

MEDIA_URL = "media/"
MEDIA_ROOT = Path(os.environ.get("MEDIA_ROOT", BASE_DIR / "media"))

# Geüploade bestanden worden niet als statische map opengezet: klusfoto's en
# klusdossiers staan niet op een openbaar adres. Ze gaan langs een view die
# controleert of iemand is ingelogd (klussen.views.media_bestand).
#
# Dat kost Django-tijd per bestand. Voor zes medewerkers is dat prima. Zodra
# nginx ervoor staat neemt die het uitleveren over: zet GEBRUIK_X_ACCEL aan en
# geef nginx een interne location op MEDIA_INTERN_PAD die naar MEDIA_ROOT wijst.
# Django doet dan alleen nog de rechtencontrole. Dat is taak T2 in CONTEXT.md.
GEBRUIK_X_ACCEL = os.environ.get("GEBRUIK_X_ACCEL", "0") == "1"
MEDIA_INTERN_PAD = "/intern-media/"

# De manifest-variant hasht bestandsnamen zodat browsers oude CSS niet
# vasthouden. Die vraagt om een collectstatic, dus lokaal draaien we zonder.
STATIC_BACKEND = (
    "django.contrib.staticfiles.storage.StaticFilesStorage"
    if DEBUG
    else "whitenoise.storage.CompressedManifestStaticFilesStorage"
)

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": STATIC_BACKEND},
}

# Foto's komen rechtstreeks van een telefooncamera; die zijn groot.
DATA_UPLOAD_MAX_MEMORY_SIZE = 25 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024
# Django weigert standaard een post met meer dan 1000 velden of 100 bestanden
# met een kale "400 Bad Request". De werkplanning stuurt per geselecteerde cel
# een veld (tot uren.views.PLANNING_MAX_CELLEN), en een fotodropbox kan meer
# dan 100 foto's bevatten.
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10_000
DATA_UPLOAD_MAX_NUMBER_FILES = 500

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Koppeling met Claude (koppeling/, offerte 2026-O01 onderdeel 2): waar Claude
# na "Toestaan" naartoe terug mag. Precies deze adressen (en localhost, voor
# Claude Code); zie koppeling.oauth.redirect_toegestaan.
CLAUDE_REDIRECT_URIS = env_lijst(
    "KLUSAPP_CLAUDE_REDIRECT_URIS",
    "https://claude.ai/api/mcp/auth_callback,https://claude.com/api/mcp/auth_callback",
)

# Mail: de wekelijkse back-up van uren en aanwezigheid (uren/backup.py) en
# "wachtwoord vergeten". Afzender is het SMTP-account zelf, op de server
# kennismaken@handigerai.nl; waar de back-up heen gaat, zet de eigenaar op
# Mijn profiel. Zonder EMAIL_HOST gaat er niets de deur uit: lokaal schrijft
# Django mail dan naar de console.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "")
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_SSL = EMAIL_PORT == 465
EMAIL_USE_TLS = not EMAIL_USE_SSL
EMAIL_TIMEOUT = 30
EMAIL_BACKEND = (
    "django.core.mail.backends.smtp.EmailBackend"
    if EMAIL_HOST
    else "django.core.mail.backends.console.EmailBackend"
)
DEFAULT_FROM_EMAIL = EMAIL_HOST_USER or "klusapp@localhost"

# De link in een "wachtwoord vergeten"-mail werkt een dag, niet de standaard
# drie: lang genoeg om hem 's avonds pas te openen, kort genoeg dat een oude
# mail in een inbox geen open deur blijft.
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24

X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

if not DEBUG:
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
