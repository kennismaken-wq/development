from datetime import date, timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from django.db import IntegrityError, transaction
from django.core.files.storage import default_storage
from django.db.models import Case, Count, F, IntegerField, Max, Prefetch, Q, Value, When
from django.db.models.functions import Lower
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from klussen import gesprek, voorbeeld
from klussen.models import Bijlage, Klus
from uren.models import Uurblok
from uren import backup, bezetting, totalen

from .forms import (
    BackupMailForm,
    EigenGegevensForm,
    EigenWachtwoordForm,
    MedewerkerForm,
    NieuweMedewerkerForm,
)
from .models import Medewerker, Meekijkmoment
from . import testgegevens as demo_gegevens
from .rechten import alleen_eigenaar
from .tegels import zichtbare_profieltegels, zichtbare_tegels

# Loondossier heeft twee ingangen. Op Android staat in hun assetlinks.json
# dat de app elk adres van mijn.loondossier.nl mag afvangen, dus daar opent
# de app vanzelf als hij geinstalleerd is. Op een iPhone geldt dat maar voor
# een pad: /open-app/. Wie dat pad opent zonder de app te hebben, komt op een
# foutpagina, en of de app er staat kan iOS ons niet vertellen. Daarom vragen
# we het daar een keer en onthouden we het antwoord op het toestel zelf.
LOONDOSSIER_WEB = "https://mijn.loondossier.nl/Aanmelden"
LOONDOSSIER_APP = "https://mijn.loondossier.nl/open-app/"


def _onderdelen_met_cijfers(gebruiker, vandaag, maandag, zondag, uren):
    """De tegels voor het startscherm, elk met één regel die iets zegt wat je
    anders had moeten opzoeken: hoeveel klussen er lopen, wie er vandaag is.

    De lijsten komen uit medewerkers/tegels.py, dezelfde bron als de
    navigatiebalk — wie wat mag zien staat dus op één plek.
    """
    actieve_klussen = Klus.objects.filter(actief=True).count()
    fotos = Bijlage.objects.filter(soort=Bijlage.Soort.FOTO).count()

    info = {
        "mijn_uren": f"{uren['week']} u deze week",
        "klussen": f"{actieve_klussen} lopend",
        "fotos": f"{fotos} foto's",
        "loonstrook": "bij Loondossier",
    }

    if gebruiker.is_eigenaar:
        in_dienst = Medewerker.objects.filter(uit_dienst_sinds__isnull=True).count()
        # Zelfde rekensom als de werkplanning: het vaste rooster, met wat
        # er voor vandaag is afgeweken. Alleen de rijen tellen zou op een
        # gewone dag 0 geven, want die staan er alleen bij een afwijking.
        aanwezig, ingeroosterd = bezetting.aantal_aanwezig(vandaag)
        gewerkt_deze_week = (
            Uurblok.objects.filter(datum__range=(maandag, zondag))
            .values("medewerker")
            .distinct()
            .count()
        )
        info["team"] = f"{in_dienst} in dienst"
        info["aanwezigheid"] = f"{aanwezig} van {ingeroosterd} aanwezig"
        info["urenexport"] = f"{vandaag:%B}".lower()
        info["cijfers"] = f"het jaar {vandaag.year}"
        from klanten.models import Klant

        info["klanten"] = f"{Klant.objects.count()} klanten"
        info["planbord"] = f"{gewerkt_deze_week} aan het werk"

    onderdelen = zichtbare_tegels(gebruiker) + zichtbare_profieltegels(gebruiker)

    # Het planbord staat sinds 17-09 niet in de navigatiebalk (zie
    # medewerkers/tegels.py), maar hoort wel op het startscherm: het is het
    # scherm dat Maarten 's ochtends opent.
    if gebruiker.is_eigenaar:
        # Op plek twee, niet achteraan: dit is het scherm dat de eigenaar
        # 's ochtends als eerste opent na zijn eigen uren.
        onderdelen.insert(
            1,
            {"titel": "Weekoverzicht", "icoon": "planbord", "url_naam": "planbord",
             "url": reverse("planbord"), "extern": False},
        )

    # Het springspel (meerwerk, offerte 2026-O01) staat achteraan bij de apps,
    # niet in de navigatiebalk: je speelt het af en toe, je werkt er niet mee.
    onderdelen.append(
        {"titel": "Game", "icoon": "spel", "url_naam": "spel", "url": reverse("spel"), "extern": False}
    )
    # Ons team (fase 2): wie er werkt en werkte, met hun foto's, klussen en
    # score. Naast de Game, want ook dit open je af en toe.
    onderdelen.append(
        {"titel": "Ons team", "icoon": "medewerkers", "url_naam": "team", "url": reverse("team"), "extern": False}
    )
    # Ideeënbus (fase 2): iedereen kan ideeën insturen en liken.
    onderdelen.append(
        {"titel": "Ideeënbus", "icoon": "idee", "url_naam": "ideeen", "url": reverse("ideeen"), "extern": False}
    )

    for onderdeel in onderdelen:
        onderdeel["info"] = info.get(onderdeel.get("url_naam"), "")

    # Start en Mijn profiel staan al in de balk; die hoeven hier niet ook nog.
    return [o for o in onderdelen if o.get("url_naam") not in ("mijn_profiel", "start")]


@login_required
def start(request):
    """Het beginscherm: een begroeting, je uren van deze week als widget, de
    klussen waar je het laatst uren op hebt geschreven en de laatst toegevoegde
    foto's.
    Navigatie zit niet meer hier maar in de zijbalk (basis.html) — die krijgt
    zijn tegels via de context processor, dus hoeft hier niet te worden
    meegegeven.
    """
    vandaag = timezone.localdate()
    maandag = vandaag - timedelta(days=vandaag.weekday())
    zondag = maandag + timedelta(days=6)

    # Niet beperkt tot deze week: de klus waar je het laatst aan werkte staat
    # vooraan, ook als dat vorige week was. Alleen actieve klussen: een
    # afgeronde klus hoort niet meer bovenaan het startscherm.
    # Ook de klussen waar je bij betrokken bent maar nog geen uren op hebt
    # (de eigenaar zette je erbij, of je tikte zelf "Meedoen"): die komen
    # achteraan, na je klussen met uren.
    klussen_recent = list(
        Klus.objects.annotate(
            laatste_uur=Max("uurblokken__datum", filter=Q(uurblokken__medewerker=request.user))
        )
        .filter(Q(laatste_uur__isnull=False) | Q(betrokkenen=request.user), actief=True)
        .distinct()
        .prefetch_related(
            Prefetch(
                "bijlagen",
                queryset=Bijlage.objects.zichtbaar_voor(request.user).order_by("-datum", "-toegevoegd_op"),
                to_attr="voorbeeld_bijlagen",
            )
        )
        .order_by(F("laatste_uur").desc(nulls_last=True), "naam")[:10]
    )
    # Zelfde gewaaierde voorproefje als op het foto's-scherm (klussen/views.py:fotos).
    for klus in klussen_recent:
        klus.voorbeeld_items, klus.voorbeeld_meer = voorbeeld.items_voor_stapel(klus)
    gesprek.zet_tellers(request.user, klussen_recent)

    uren_stats = totalen.totaal_en_week(request.user, maandag, zondag)

    recente_fotos = (
        Bijlage.objects.zichtbaar_voor(request.user)
        .filter(soort=Bijlage.Soort.FOTO, klus__isnull=False)
        .select_related("klus")
        .order_by("-toegevoegd_op")[:20]
    )

    # Dagen deze maand waarop je op een klus stond en nog geen uren schreef
    # (Thijmen, 16-12-2026): rood in de maandwidget, met een rode knop die
    # meteen naar de oudste van die dagen gaat. Zelfde regel als Ons team en
    # de urenherinnering (uren/bezetting.urendekking).
    maandwidget = totalen.maand_heatmap(request.user, vandaag)
    missend = bezetting.urendekking([request.user], vandaag, vanaf=vandaag.replace(day=1))[request.user.pk]["missend"]
    missende_dagen = {datum for datum, _ in missend}
    for week in maandwidget["weken"]:
        for cel in week:
            cel["mist"] = cel["datum"] in missende_dagen
    uren_missen = (
        {"aantal": len(missend), "eerste": min(missende_dagen)} if missend else None
    )

    return render(
        request,
        "start.html",
        {
            "vandaag": vandaag,
            "uren_missen": uren_missen,
            "installeerbalk": settings.INSTALLEERBALK,
            "onderdelen": _onderdelen_met_cijfers(request.user, vandaag, maandag, zondag, uren_stats),
            # TIJDELIJK: de opruimknop verschijnt alleen zolang er
            # testmedewerkers in de database staan.
            "testgegevens_aanwezig": request.user.is_eigenaar
            and settings.TESTFUNCTIES
            and Medewerker.objects.filter(
                username__startswith=demo_gegevens.VOORVOEGSEL
            ).exists(),
            # TIJDELIJK: met één tik als medewerker verder, om te testen. Op
            # Maartens omgeving staat de knop alleen op de medewerkerpagina.
            "wisselbaar": _wisselbaar() if request.user.kan_meekijken and settings.TESTFUNCTIES else [],
            "klussen_recent": klussen_recent,
            "uren_stats": uren_stats,
            "maandwidget": maandwidget,
            "recente_fotos": recente_fotos,
        },
    )


def _op_slot(formulier):
    """Alle velden op slot, voor de leesstand van medewerkers/_gegevens.html.

    Ook het fotoveld: anders opent een tik op de foto de fotokiezer terwijl
    de rest van het scherm op slot staat. Het script in die template zet ze
    allemaal tegelijk weer open.
    """
    for naam, veld in formulier.fields.items():
        veld.widget.attrs["disabled"] = True
        # Een streepje bij wat niet is ingevuld; anders staat er een kopje
        # met niets eronder en lijkt het scherm half geladen.
        veld.widget.attrs.setdefault("placeholder", "—")
        # Een datumveld toont geen placeholder maar "dd/mm/jjjj". Leeg en op
        # slot wordt het daarom een tekstvak; het script in _gegevens.html
        # maakt er bij het wijzigen weer een datumveld van (data-type).
        # (Django bewaart het type als input_type, niet tussen de attrs.)
        if getattr(veld.widget, "input_type", "") == "date" and not formulier[naam].value():
            veld.widget.input_type = "text"
            veld.widget.attrs["data-type"] = "date"


@login_required
def mijn_profiel(request):
    """Je eigen gegevens: bekijken en wijzigen, plus wachtwoord en uitloggen.

    Allebei de formulieren staan ingeklapt op deze pagina en versturen naar
    dit adres; je blijft dus op /mijn-profiel/ in plaats van heen en weer te
    springen tussen schermen. Na opslaan een omleiding naar dezelfde pagina,
    zodat verversen niet opnieuw opslaat.
    """
    # De gegevens staan er altijd als formulier, alleen niet bewerkbaar. Met
    # "Gegevens wijzigen" gaan dezelfde velden open, zodat het scherm niet
    # verspringt tussen een lees- en een schrijfversie.
    bewerken = request.GET.get("bewerken") == "1"
    gegevens = EigenGegevensForm(instance=request.user)
    wachtwoord = EigenWachtwoordForm(request.user)
    eigenaar = request.user.is_eigenaar
    backupformulier = BackupMailForm(instance=request.user) if eigenaar else None

    if request.method == "POST":
        actie = request.POST.get("actie")
        if actie in ("backup", "backuptest"):
            # Alleen een eigenaar; een medewerker ziet het blok niet, en een
            # zelfgemaakte POST bestaat voor hem net zo min (zie rechten.py).
            if not eigenaar:
                raise Http404
            backupformulier = BackupMailForm(request.POST, instance=request.user)
            if backupformulier.is_valid():
                backupformulier.save()
                if actie == "backup":
                    messages.success(request, "Het back-upadres is opgeslagen.")
                else:
                    _testmail_sturen(request)
                return redirect("mijn_profiel")
        elif actie == "wachtwoord":
            wachtwoord = EigenWachtwoordForm(request.user, request.POST)
            if wachtwoord.is_valid():
                wachtwoord.opslaan()
                # Zonder dit ben je na het wijzigen je eigen sessie kwijt.
                update_session_auth_hash(request, request.user)
                messages.success(request, "Je wachtwoord is gewijzigd.")
                return redirect("mijn_profiel")
        else:
            gegevens = EigenGegevensForm(request.POST, request.FILES, instance=request.user)
            if gegevens.is_valid():
                gegevens.save()
                messages.success(request, "Je gegevens zijn bijgewerkt.")
                return redirect("mijn_profiel")

    # Bij een fout blijft het formulier open staan, anders zie je niet waarom
    # er niets is opgeslagen.
    bewerken = bewerken or bool(gegevens.errors)
    if not bewerken:
        _op_slot(gegevens)

    return render(
        request,
        "profiel.html",
        {
            "formulier": gegevens,
            "bewerken": bewerken,
            "wachtwoordformulier": wachtwoord,
            "open_wachtwoord": wachtwoord.errors,
            "backupformulier": backupformulier,
            "open_backup": backupformulier is not None and backupformulier.errors,
        },
    )


def _testmail_sturen(request):
    """De echte back-up, nu meteen en alleen naar het eigen adres: zo zie je
    of hij aankomt zonder op maandag te wachten."""
    adres = request.user.backup_email
    if not adres:
        messages.error(request, "Vul eerst een adres in om een testmail naartoe te sturen.")
        return
    if not settings.EMAIL_HOST and not settings.DEBUG:
        messages.error(request, "Mail versturen is op deze server nog niet ingesteld.")
        return
    try:
        backup.backup_mail([adres], test=True).send()
    except Exception:
        messages.error(request, "Versturen lukte niet. Probeer het later nog eens of laat het HandigerAI weten.")
        return
    messages.success(request, f"Testmail verstuurd naar {adres}.")


@login_required
def in_aanbouw(request):
    """Tijdelijke view voor schermen die nog gebouwd worden.

    Ze hebben nu al een geregistreerde url-naam, zodat de rest van de app
    ernaar kan verwijzen zonder dat er halverwege links omgehangen moeten
    worden. Zie config/urls.py.
    """
    return render(request, "in_aanbouw.html", status=404)


@login_required
def loonstrook(request):
    """Doorsturen naar Loondossier: naar de app als die er is, anders naar
    de website."""
    useragent = request.headers.get("User-Agent", "")
    op_iphone = any(toestel in useragent for toestel in ("iPhone", "iPad", "iPod"))
    if not op_iphone:
        # Android regelt dit zelf; op een computer is er geen app.
        return redirect(LOONDOSSIER_WEB)
    return render(request, "loonstrook.html", {"app_adres": LOONDOSSIER_APP, "web_adres": LOONDOSSIER_WEB})


def _te_beheren(gebruiker):
    """Wie deze gebruiker mag zien en bewerken, in de volgorde waarin je een
    ploeg leest: eerst de eigenaars, daarna de medewerkers, en binnen die
    twee op voornaam.

    De volgorde staat expliciet in een Case en leunt niet op de alfabetische
    volgorde van de rolnamen zelf — anders verschuift de lijst zodra er ooit
    een rol bijkomt of er een anders gaat heten.
    """
    return (
        Medewerker.objects.annotate(
            rolvolgorde=Case(
                When(rol=Medewerker.Rol.EIGENAAR, then=Value(0)),
                default=Value(1),
                output_field=IntegerField(),
            )
        )
        .order_by("rolvolgorde", Lower("first_name"), Lower("last_name"), "username")
    )


@alleen_eigenaar
def medewerker_lijst(request):
    """Medewerkers is opgegaan in Ons team (16-12-2026): daar staat onder
    elke foto de urenstand en op de pagina van de persoon wat er mist. Het
    oude adres blijft werken voor bladwijzers."""
    return redirect("team")


@alleen_eigenaar
def medewerker_nieuw(request):
    if request.method == "POST":
        formulier = NieuweMedewerkerForm(request.POST, request.FILES)
        medewerker = None
        if formulier.is_valid():
            try:
                with transaction.atomic():
                    medewerker = formulier.save()
            except IntegrityError:
                # Twee keer tegelijk verstuurd (dubbel tikken): de eerste staat
                # er al, de tweede botst op de gebruikersnaam. Geen foutpagina
                # maar een gewone melding (stresstest 03-10-2026, B16).
                formulier.add_error("username", "Er bestaat al een gebruiker met deze gebruikersnaam.")
        if medewerker and not medewerker.is_active:
            messages.success(request, f"{medewerker.naam} staat bij de Legends op Ons team.")
            return redirect("team")
        if medewerker:
            messages.success(
                request,
                f"{medewerker.naam} kan inloggen met gebruikersnaam “{medewerker.username}” "
                "en het wachtwoord dat je net hebt gekozen.",
            )
            return redirect("team")
    else:
        formulier = NieuweMedewerkerForm(initial={"in_dienst_sinds": timezone.localdate()})
    return render(
        request, "medewerkers/form.html", {"formulier": formulier, "nieuw": True, "bewerken": True}
    )


def _eigen_rol_op_slot(formulier, medewerker, gebruiker):
    """Je eigen rol kun je niet veranderen. Zet een eigenaar zichzelf op
    "medewerker", dan komt hij hier nooit meer terug — en is hij de enige
    eigenaar, dan kan niemand in de app het nog terugdraaien. Zelfde reden
    als waarom je jezelf niet uit dienst kunt zetten (medewerker_dienst).
    Een uitgeschakeld veld negeert wat er gepost wordt en houdt de huidige
    waarde, dus dit geldt ook voor een geknutselde POST."""
    if medewerker.pk == gebruiker.pk:
        formulier.fields["rol"].disabled = True
        formulier.fields["rol"].widget.attrs["data-blijft-op-slot"] = ""
        formulier.fields["rol"].help_text = "Je eigen rol kun je niet wijzigen."


@alleen_eigenaar
def medewerker_bewerken(request, pk):
    """Werkt als Mijn profiel: eerst lezen, "Gegevens wijzigen" zet de velden
    open, na opslaan terug naar dezelfde pagina in de leesstand."""
    medewerker = get_object_or_404(_te_beheren(request.user), pk=pk)
    bewerken = request.GET.get("bewerken") == "1"
    if request.method == "POST":
        formulier = MedewerkerForm(request.POST, request.FILES, instance=medewerker)
        _eigen_rol_op_slot(formulier, medewerker, request.user)
        if formulier.is_valid():
            formulier.save()
            messages.success(request, f"{medewerker.naam} is bijgewerkt.")
            return redirect("medewerker_bewerken", pk=medewerker.pk)
        # Bij een fout blijft het formulier open, anders zie je niet waarom
        # er niets is opgeslagen.
        bewerken = True
    else:
        formulier = MedewerkerForm(instance=medewerker)
        _eigen_rol_op_slot(formulier, medewerker, request.user)
    if not bewerken:
        _op_slot(formulier)
    return render(
        request,
        "medewerkers/form.html",
        {
            "formulier": formulier, "nieuw": False, "medewerker": medewerker, "bewerken": bewerken,
            # De knop "Kijk mee in het account van ..." (zie wissel_naar).
            "meekijkbaar": request.user.kan_meekijken and _wisselbaar().filter(pk=medewerker.pk).exists(),
        },
    )


@alleen_eigenaar
def medewerker_kaart(request, pk):
    """De gegevens van één medewerker om te lezen, als fragment: het
    weekoverzicht toont dit in een venster bij een klik op een naam."""
    persoon = get_object_or_404(_te_beheren(request.user), pk=pk)
    return render(request, "medewerkers/_persoonkaart.html", {"persoon": persoon})


@alleen_eigenaar
def medewerker_dienst(request, pk):
    """Uit dienst zetten of terughalen.

    Uit dienst betekent: kan niet meer inloggen, blijft wel in de overzichten
    van vroeger staan, met uren, foto's en aanwezigheid. Definitief weghalen
    kan daarna apart, zie medewerker_verwijderen.
    """
    medewerker = get_object_or_404(_te_beheren(request.user), pk=pk)
    if request.method != "POST":
        return redirect("team")
    if medewerker.pk == request.user.pk:
        messages.error(request, "Je kunt jezelf niet uit dienst zetten.")
        return redirect("team")

    if medewerker.uit_dienst_sinds:
        medewerker.uit_dienst_sinds = None
        medewerker.is_active = True
        bericht = f"{medewerker.naam} is weer in dienst en kan weer inloggen."
    else:
        medewerker.uit_dienst_sinds = timezone.localdate()
        medewerker.is_active = False
        bericht = f"{medewerker.naam} staat uit dienst. De uren en foto's blijven bewaard."
    medewerker.save()
    messages.success(request, bericht)
    return redirect("team")


@alleen_eigenaar
@require_POST
def medewerker_verwijderen(request, pk):
    """Iemand die uit dienst is definitief weghalen, met zijn uren en
    aanwezigheid (op verzoek van Thijmen, 05-10-2026). Alleen vanuit uit
    dienst, zodat het altijd twee bewuste stappen zijn.

    Foto's en documenten blijven: ze horen bij de klus, niet bij de persoon.
    Ook als ze aan een uurblok hingen (Bijlage.uurblok is SET_NULL), en
    "toegevoegd door" wordt leeg. Een document dat alleen voor deze persoon
    was opengezet, zou zonder hem voor iedereen zichtbaar worden (een lege
    zichtbaar_voor betekent "iedereen"); dat zetten we op de eigenaar die
    verwijdert, die alles toch al ziet.
    """
    medewerker = get_object_or_404(_te_beheren(request.user), pk=pk)
    if medewerker.pk == request.user.pk:
        messages.error(request, "Je kunt jezelf niet verwijderen.")
        return redirect("team")
    if not medewerker.uit_dienst_sinds:
        messages.error(request, f"Zet {medewerker.naam} eerst uit dienst.")
        return redirect("team")

    with transaction.atomic():
        alleen_voor_hem = Bijlage.objects.filter(zichtbaar_voor=medewerker).annotate(
            aantal=Count("zichtbaar_voor")
        ).filter(aantal=1)
        for bijlage in alleen_voor_hem:
            bijlage.zichtbaar_voor.add(request.user)
        uren = Uurblok.objects.filter(medewerker=medewerker).delete()[1].get("uren.Uurblok", 0)
        foto = medewerker.profielfoto.name
        naam = medewerker.naam
        medewerker.delete()
        if foto:
            transaction.on_commit(lambda: default_storage.delete(foto))

    messages.success(
        request,
        f"{naam} is verwijderd, met {uren} uurblok{'' if uren == 1 else 'ken'}. Foto's en documenten blijven staan.",
    )
    return redirect("team")


@alleen_eigenaar
def testgegevens(request):
    """TIJDELIJK — nepmedewerkers met uren aanmaken of weghalen.

    Staat onderaan het rastermenu. Zie medewerkers/testgegevens.py.
    Uit op Maartens echte omgeving, net als het wisselen hieronder
    (settings.TESTFUNCTIES; stresstest 03-10-2026, B3).
    """
    if not settings.TESTFUNCTIES:
        raise Http404
    if request.method != "POST":
        return redirect("start")

    if request.POST.get("actie") == "opruimen":
        aantal = demo_gegevens.opruimen()
        messages.success(request, f"{aantal} testmedewerkers en hun uren zijn verwijderd.")
        return redirect("start")

    gekozen = request.POST.get("week")
    try:
        dag = date.fromisoformat(gekozen) if gekozen else timezone.localdate()
    except ValueError:
        dag = timezone.localdate()

    mensen, blokken = demo_gegevens.aanmaken(dag)
    maandag, zondag = demo_gegevens.week_van(dag)
    def kort(datum):
        return datum.strftime("%d %B").lstrip("0")

    messages.success(
        request,
        f"{mensen} testmedewerkers met {blokken} uurblokken in de week van "
        f"{kort(maandag)} tot {kort(zondag)}.",
    )
    return redirect("start")


# ── Meekijken in het account van een medewerker ─────────────────────────────
# Sinds 11-12-2026 een echte functie (Maarten: "dan kom ik in de omgeving van
# die persoon, zijn dashboard etc."), maar alleen voor wie mag_meekijken heeft:
# Maarten en Pieter. De knop staat op de pagina van de medewerker; elk bezoek
# komt in het logboek (Meekijkmoment) en de balk in basis.html maakt op elk
# scherm duidelijk in wiens account je zit.
# Oorspronkelijk een testhulpmiddel:
# Zolang we bouwen, wil je snel zien wat een medewerker ziet zonder uit te
# loggen en een wachtwoord te zoeken. Een eigenaar kan daarom met één tik als
# medewerker verder, en via de balk bovenaan elk scherm weer terug.
# Dit is meekijken in iemands account zonder zijn wachtwoord, dus het staat
# uit op Maartens echte omgeving (settings.TESTFUNCTIES, docs/DEPLOY.md). Alles hangt aan wissel_naar, wissel_terug, _wisselbaar, de
# context processor "wissel" en de twee blokken in start.html en basis.html.
SESSIE_WISSEL = "gewisseld_van"
BACKEND = "django.contrib.auth.backends.ModelBackend"


def _wisselbaar():
    """Alleen medewerkers die nog in dienst zijn, nooit een andere eigenaar."""
    return Medewerker.objects.filter(
        rol=Medewerker.Rol.MEDEWERKER, is_active=True, uit_dienst_sinds__isnull=True
    ).order_by(Lower("first_name"), Lower("last_name"), "username")


@require_POST
@alleen_eigenaar
def wissel_naar(request, pk):
    if not request.user.kan_meekijken:
        raise Http404
    doel = get_object_or_404(_wisselbaar(), pk=pk)
    eigen = request.user.pk
    Meekijkmoment.objects.create(eigenaar=request.user, medewerker=doel)
    # login() maakt de sessie leeg als er iemand anders inlogt, dus pas
    # daarna onthouden wie je eigenlijk bent.
    login(request, doel, backend=BACKEND)
    # Geen melding: de balk bovenaan elk scherm zegt het al.
    request.session[SESSIE_WISSEL] = eigen
    # Vanuit "Ontbreekt nog" op Ons team (16-12-2026): meteen naar die dag in
    # zijn uren, om ze in te vullen. Alleen een datum, geen vrij adres, zodat
    # dit nergens anders heen kan sturen.
    try:
        dag = date.fromisoformat(request.POST.get("dag", ""))
    except ValueError:
        dag = None
    if dag:
        return redirect(f"{reverse('mijn_uren')}?dag={dag.isoformat()}")
    return redirect("start")


@require_POST
@login_required
def wissel_terug(request):
    eigen_pk = request.session.get(SESSIE_WISSEL)
    # alle en niet objects: ook het verborgen HandigerAI-account moet terug
    # kunnen (stresstest 03-10-2026, B4).
    eigen = Medewerker.alle.filter(
        pk=eigen_pk, rol=Medewerker.Rol.EIGENAAR, is_active=True
    ).first()
    if eigen is None:
        return redirect("start")
    Meekijkmoment.objects.filter(
        eigenaar=eigen, medewerker=request.user, gestopt__isnull=True
    ).update(gestopt=timezone.now())
    bekeken = request.user
    login(request, eigen, backend=BACKEND)
    messages.success(request, f"Je bent weer {eigen.naam}.")
    if _te_beheren(eigen).filter(pk=bekeken.pk).exists():
        return redirect("team_persoon", pk=bekeken.pk)
    return redirect("start")
