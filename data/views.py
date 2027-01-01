from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.formats import date_format, localize
from django.views.generic import ListView, View

from .exports import Exporter
from .forms import DataForm, ExportForm
from .models import Sample, Selection


# Samples, columns and rows according to the user's selection in self.form.
class DataMixin:
    # Form filled from the user's saved selection, or in its default state.
    def get_form(self):
        try:
            selection = Selection.objects.get(
                pk=self.request.GET.get("s"),
                user=self.request.user,
            )
        except (Selection.DoesNotExist, ValidationError):
            return DataForm()
        return DataForm(selection.data)

    def get_queryset(self):
        queryset = (
            Sample.objects.select_related("sampling", "locality")
            .prefetch_related("measurements")
            .order_by("-sampling__sampling_date", "original_id")
        )
        if self.form.is_valid():
            date_from = self.form.cleaned_data["date_from"]
            date_to = self.form.cleaned_data["date_to"]
            waterbody_types = self.form.cleaned_data["waterbody_types"]
            projects = self.form.cleaned_data["projects"]
            if date_from:
                queryset = queryset.filter(sampling__sampling_date__gte=date_from)
            if date_to:
                queryset = queryset.filter(sampling__sampling_date__lte=date_to)
            if waterbody_types:
                queryset = queryset.filter(
                    locality__waterbody_type__in=waterbody_types
                )
            if projects:
                queryset = queryset.filter(sampling__project__in=projects)
        return queryset

    # Selected columns as {name: label}, base columns first, then parameters.
    def get_columns(self):
        if not self.form.is_valid():
            return dict(self.form.COLUMNS)

        columns = {
            name: label
            for name, label in self.form.COLUMNS
            if name in self.form.cleaned_data["columns"]
        }
        for name, field in self.form.fields.items():
            if name.startswith("parameter_") and self.form.cleaned_data[name]:
                columns[name] = field.label
        return columns or dict(self.form.COLUMNS)

    def get_rows(self, samples, columns):
        return [self.get_row(sample, columns) for sample in samples]

    # Values of one sample in the same order as the columns.
    def get_row(self, sample, columns):
        values = {
            "original_id": sample.original_id,
            "sampling_date": self.format_date(sample.sampling.sampling_date),
            "reference_code": sample.sampling.reference_code,
            "locality": sample.locality.name,
            "sampling_site": sample.sampling_site,
        }
        for measurement in sample.measurements.all():
            value = self.format_number(measurement.value)
            if measurement.operator != "=":
                value = f"{measurement.operator} {value}"
            values[f"parameter_{measurement.parameter_id}"] = value
        return [values.get(name, "") for name in columns]

    # Plain values by default, a view can format them for display.
    def format_date(self, value):
        return value

    def format_number(self, value):
        return value


class DataListView(DataMixin, ListView):
    template_name = "data/list.html"
    context_object_name = "samples"
    paginate_by = 50

    def get(self, request, *args, **kwargs):
        self.form = self.get_form()
        return super().get(request, *args, **kwargs)

    # Save the submitted selection and redirect to its URL.
    def post(self, request, *args, **kwargs):
        self.form = DataForm(request.POST)
        if not self.form.is_valid():
            return super().get(request, *args, **kwargs)

        # Store submitted values, not cleaned ones, so that dates fit into JSON.
        data = {
            name: self.form[name].data
            for name, value in self.form.cleaned_data.items()
            if value
        }
        if not data:
            return redirect("data:list")

        selection = Selection.objects.create(user=request.user, data=data)
        return redirect(f"{reverse('data:list')}?s={selection.pk}")

    def format_date(self, value):
        return date_format(value, "j. n. Y")

    def format_number(self, value):
        return localize(value)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        columns = self.get_columns()
        context["form"] = self.form
        context["export_form"] = ExportForm()
        context["columns"] = columns.values()
        context["rows"] = self.get_rows(context["samples"], columns)
        return context


# Export of the whole selection, with the same columns and rows as the table.
class ExportView(DataMixin, View):
    def get(self, request, *args, **kwargs):
        export_form = ExportForm(request.GET)
        if not export_form.is_valid():
            return redirect("data:list")

        self.form = self.get_form()
        columns = self.get_columns()
        rows = self.get_rows(self.get_queryset(), columns)

        file_format = export_form.cleaned_data["format"]
        return Exporter(list(columns.values()), rows, file_format).get_response()
