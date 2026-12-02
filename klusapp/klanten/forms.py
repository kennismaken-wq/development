from django import forms

from .models import Klant, sleutel_van


class KlantForm(forms.ModelForm):
    class Meta:
        model = Klant
        fields = ["naam", "contactpersoon", "email", "telefoon", "adres", "postcode", "plaats", "notitie"]
        widgets = {
            "naam": forms.TextInput(attrs={"autocapitalize": "words", "autocomplete": "off"}),
            "contactpersoon": forms.TextInput(attrs={"autocapitalize": "words", "autocomplete": "off"}),
            "email": forms.EmailInput(attrs={"autocomplete": "off", "inputmode": "email", "autocapitalize": "none"}),
            "telefoon": forms.TextInput(attrs={"autocomplete": "off", "inputmode": "tel"}),
            "adres": forms.TextInput(attrs={"autocapitalize": "words", "autocomplete": "off"}),
            "postcode": forms.TextInput(attrs={"autocapitalize": "characters", "autocomplete": "off"}),
            "plaats": forms.TextInput(attrs={"autocapitalize": "words", "autocomplete": "off"}),
            "notitie": forms.Textarea(attrs={"rows": 3}),
        }
        labels = {
            "naam": "Naam",
            "contactpersoon": "Contactpersoon",
            "email": "E-mail",
            "telefoon": "Telefoon",
            "adres": "Factuuradres",
            "postcode": "Postcode",
            "plaats": "Plaats",
            "notitie": "Notitie",
        }

    def clean_naam(self):
        naam = " ".join(self.cleaned_data["naam"].split())
        # Twee klanten met dezelfde naam kan niet: de naam is de koppeling
        # met de klussen. Samenvoegen doen we niet stilletjes.
        dubbel = Klant.objects.filter(sleutel=sleutel_van(naam)).exclude(pk=self.instance.pk).first()
        if dubbel:
            raise forms.ValidationError(f"Er is al een klant met de naam {dubbel.naam}.")
        return naam
