from django import forms

from .models import Parameter, Project, WaterbodyType


# Multiple choice that ignores records deleted since the selection was saved.
class ExistingRecordsField(forms.ModelMultipleChoiceField):
    widget = forms.CheckboxSelectMultiple

    def clean(self, value):
        if value:
            value = self.queryset.filter(pk__in=value).values_list("pk", flat=True)
        return super().clean(list(value or []))


class DataForm(forms.Form):
    COLUMNS = [
        ("original_id", "Vzorek"),
        ("sampling_date", "Datum odběru"),
        ("reference_code", "Odběr"),
        ("locality", "Lokalita"),
        ("sampling_site", "Místo odběru"),
    ]

    date_from = forms.DateField(
        label="Datum odběru od",
        widget=forms.DateInput(attrs={"type": "date"}),
        required=False,
    )
    date_to = forms.DateField(
        label="Datum odběru do",
        widget=forms.DateInput(attrs={"type": "date"}),
        required=False,
    )
    waterbody_types = ExistingRecordsField(
        label="Typ vodní plochy",
        queryset=WaterbodyType.objects.order_by("name"),
        required=False,
    )
    projects = ExistingRecordsField(
        label="Projekt",
        queryset=Project.objects.order_by("name"),
        required=False,
    )
    columns = forms.MultipleChoiceField(
        label="Zobrazená pole",
        choices=COLUMNS,
        initial=[name for name, label in COLUMNS],
        widget=forms.CheckboxSelectMultiple,
        required=False,
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for parameter in Parameter.objects.order_by("name"):
            self.fields[f"parameter_{parameter.pk}"] = forms.BooleanField(
                label=str(parameter),
                label_suffix="",
                required=False,
            )


class ExportForm(forms.Form):
    format = forms.ChoiceField(
        label="Formát souboru",
        choices=[("csv", "CSV"), ("json", "JSON"), ("xlsx", "XLSX")],
        initial="xlsx",
    )