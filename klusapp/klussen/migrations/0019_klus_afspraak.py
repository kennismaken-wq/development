from django.db import migrations, models

STANDAARD = {
    "aanleg": ("vaste_prijs", "oplevering"),
    "onderhoud": ("op_uren", "maand"),
    "van_ee": ("op_uren", "oplevering"),
}


def vul_standaard(apps, schema_editor):
    """Bestaande klussen krijgen de afspraak die bij hun soort hoort (antwoorden
    van Maarten, 05-11-2026). De uitzonderingen zet hij zelf om."""
    Klus = apps.get_model("klussen", "Klus")
    for soort, (afrekening, periode) in STANDAARD.items():
        Klus.objects.filter(soort=soort, afrekening="").update(afrekening=afrekening)
        Klus.objects.filter(soort=soort, factuurperiode="").update(factuurperiode=periode)


class Migration(migrations.Migration):
    dependencies = [("klussen", "0018_notitie_sleutel")]

    operations = [
        migrations.AddField(
            model_name="klus",
            name="afrekening",
            field=models.CharField(
                blank=True, choices=[("op_uren", "Op uren"), ("vaste_prijs", "Vaste prijs")], max_length=20
            ),
        ),
        migrations.AddField(
            model_name="klus",
            name="factuurperiode",
            field=models.CharField(
                blank=True,
                choices=[
                    ("maand", "Per maand"),
                    ("kwartaal", "Per kwartaal"),
                    ("jaar", "Per jaar"),
                    ("oplevering", "Bij oplevering"),
                ],
                max_length=20,
            ),
        ),
        migrations.AddField(
            model_name="klus",
            name="begrote_uren",
            field=models.PositiveIntegerField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="klus",
            name="gefactureerd",
            field=models.BooleanField(default=False),
        ),
        migrations.RunPython(vul_standaard, migrations.RunPython.noop),
    ]
