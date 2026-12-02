from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies = []

    operations = [
        migrations.CreateModel(
            name="Klant",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("naam", models.CharField(max_length=120)),
                ("sleutel", models.CharField(editable=False, max_length=120, unique=True)),
                ("contactpersoon", models.CharField(blank=True, max_length=120)),
                ("email", models.EmailField(blank=True, max_length=254, verbose_name="e-mail")),
                ("telefoon", models.CharField(blank=True, max_length=30)),
                ("adres", models.CharField(blank=True, max_length=200, verbose_name="factuuradres")),
                ("postcode", models.CharField(blank=True, max_length=10)),
                ("plaats", models.CharField(blank=True, max_length=80)),
                ("notitie", models.TextField(blank=True)),
                ("aangemaakt_op", models.DateTimeField(auto_now_add=True)),
            ],
            options={"verbose_name": "klant", "verbose_name_plural": "klanten", "ordering": ["sleutel"]},
        ),
    ]
