import django.db.models.deletion
from django.db import migrations, models


def sleutel_van(naam):
    return " ".join((naam or "").split()).casefold()


def maak_klanten(apps, schema_editor):
    """Elke opdrachtgever die op een klus staat wordt één klant; dezelfde
    naam (ongeacht hoofdletters en spaties) is dezelfde klant. Het mailadres
    van de klus gaat mee als de klant er nog geen heeft."""
    Klus = apps.get_model("klussen", "Klus")
    Klant = apps.get_model("klanten", "Klant")
    klanten = {}
    for klus in Klus.objects.exclude(opdrachtgever="").order_by("pk"):
        sleutel = sleutel_van(klus.opdrachtgever)
        if not sleutel:
            continue
        klant = klanten.get(sleutel)
        if klant is None:
            klant, _ = Klant.objects.get_or_create(
                sleutel=sleutel, defaults={"naam": " ".join(klus.opdrachtgever.split())}
            )
            klanten[sleutel] = klant
        if klus.email and not klant.email:
            klant.email = klus.email
            klant.save(update_fields=["email"])
        Klus.objects.filter(pk=klus.pk).update(klant=klant)


class Migration(migrations.Migration):
    dependencies = [("klussen", "0019_klus_afspraak"), ("klanten", "0001_initial")]

    operations = [
        migrations.AddField(
            model_name="klus",
            name="klant",
            field=models.ForeignKey(
                blank=True,
                editable=False,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="klussen",
                to="klanten.klant",
            ),
        ),
        migrations.RunPython(maak_klanten, migrations.RunPython.noop),
    ]
