from django.core.exceptions import ValidationError
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.formats import date_format, localize
from django.views.generic import ListView

from .forms import DataForm
from .models import Sample, Selection


class DataListView(ListView):
    model = Sample
    template_name = "data/list.html"
    context_object_name = "samples"
    paginate_by = 50
    ordering = ["-sampling__sampling_date", "original_id"]

    def get_queryset(self):
        queryset = (
            super()
            .get_queryset()
            .select_related("sampling", "locality")
            .prefetch_related("measurements")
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

    # Selected columns as {name: label}, base columns first, then parameters.
    def get_columns(self, form):
        if not form.is_valid():
            return dict(form.COLUMNS)

        columns = {
            name: label
            for name, label in form.COLUMNS
            if name in form.cleaned_data["columns"]
        }
        for name, field in form.fields.items():
            if name.startswith("parameter_") and form.cleaned_data[name]:
                columns[name] = field.label
        return columns or dict(form.COLUMNS)

    # Values of one sample in the same order as the columns.
    def get_row(self, sample, columns):
        values = {
            "original_id": sample.original_id,
            "sampling_date": date_format(sample.sampling.sampling_date, "j. n. Y"),
            "reference_code": sample.sampling.reference_code,
            "locality": sample.locality.name,
            "sampling_site": sample.sampling_site,
        }
        for measurement in sample.measurements.all():
            value = localize(measurement.value)
            if measurement.operator != "=":
                value = f"{measurement.operator} {value}"
            values[f"parameter_{measurement.parameter_id}"] = value
        return [values.get(name, "") for name in columns]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        columns = self.get_columns(self.form)
        context["form"] = self.form
        context["columns"] = columns.values()
        context["rows"] = [
            self.get_row(sample, columns) for sample in context["samples"]
        ]
        return context
