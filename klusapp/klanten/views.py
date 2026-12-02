"""Het klantbestand: lijst, klantkaart en bewerken. Alleen voor de eigenaar:
contactgegevens en wat er gefactureerd is, zijn niet voor iedereen."""
from django.contrib import messages
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from medewerkers.rechten import alleen_eigenaar
from uren.kalender import als_uren
from uren.models import Uurblok
from uren.totalen import DUUR_IN_MINUTEN

from .forms import KlantForm
from .models import Klant


@alleen_eigenaar
def klanten(request):
    zoek = request.GET.get("q", "").strip()
    lijst = Klant.objects.annotate(
        aantal_klussen=Count("klussen"),
        aantal_lopend=Count("klussen", filter=Q(klussen__actief=True)),
    )
    if zoek:
        lijst = lijst.filter(
            Q(naam__icontains=zoek)
            | Q(contactpersoon__icontains=zoek)
            | Q(email__icontains=zoek)
            | Q(telefoon__icontains=zoek)
            | Q(plaats__icontains=zoek)
        )
    return render(request, "klanten/lijst.html", {"klanten": lijst, "zoek": zoek, "totaal": Klant.objects.count()})


@alleen_eigenaar
def klant_detail(request, pk):
    klant = get_object_or_404(Klant, pk=pk)
    klussen = list(klant.klussen.order_by("-actief", "naam"))
    # Uren per klus in één query; verborgen beheeraccounts tellen niet mee.
    minuten = dict(
        Uurblok.objects.filter(klus__in=klussen, medewerker__verborgen=False)
        .values("klus_id")
        .annotate(minuten=Sum(DUUR_IN_MINUTEN))
        .values_list("klus_id", "minuten")
    )
    for klus in klussen:
        klus.uren = als_uren(minuten.get(klus.pk, 0))
    return render(
        request,
        "klanten/kaart.html",
        {"klant": klant, "klussen": klussen, "totaal_uren": als_uren(sum(minuten.values()))},
    )


@alleen_eigenaar
def klant_nieuw(request):
    formulier = KlantForm(request.POST or None)
    if request.method == "POST" and formulier.is_valid():
        klant = formulier.save()
        messages.success(request, f"{klant.naam} staat in de klantenlijst.")
        return redirect(klant)
    return render(request, "klanten/form.html", {"formulier": formulier, "nieuw": True})


@alleen_eigenaar
def klant_bewerken(request, pk):
    klant = get_object_or_404(Klant, pk=pk)
    formulier = KlantForm(request.POST or None, instance=klant)
    if request.method == "POST" and formulier.is_valid():
        formulier.save()
        messages.success(request, "Opgeslagen.")
        return redirect(klant)
    return render(request, "klanten/form.html", {"formulier": formulier, "nieuw": False, "klant": klant})


@alleen_eigenaar
@require_POST
def klant_verwijderen(request, pk):
    """Alleen een klant zonder klussen: anders raakt een klus zijn klant kwijt
    en maakt de eerstvolgende opslag hem leeg weer aan."""
    klant = get_object_or_404(Klant, pk=pk)
    if klant.klussen.exists():
        messages.error(request, f"{klant.naam} heeft nog klussen en kan niet weg.")
        return redirect(klant)
    naam = klant.naam
    klant.delete()
    messages.success(request, f"{naam} is verwijderd.")
    return redirect("klanten")
