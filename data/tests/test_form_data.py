from datetime import date

from django import forms
from django.test import TestCase

from ..forms import DataForm
from ..models import GrantProvider, Parameter, Project, WaterbodyType


class DataFormTests(TestCase):
    """Check optional filters, date inputs, and base column choices."""

    def test_empty_form(self):
        """Accept an empty submission with no filters or selected columns."""
        form = DataForm(data={})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertIsNone(form.cleaned_data["date_from"])
        self.assertIsNone(form.cleaned_data["date_to"])
        self.assertEqual(list(form.cleaned_data["waterbody_types"]), [])
        self.assertEqual(list(form.cleaned_data["projects"]), [])
        self.assertEqual(form.cleaned_data["columns"], [])

    def test_date_fields(self):
        """Display both date filters as HTML date inputs with Czech labels."""
        form = DataForm()

        for name, label in (
            ("date_from", "Datum odběru od"),
            ("date_to", "Datum odběru do"),
        ):
            with self.subTest(field=name):
                self.assertEqual(form[name].label, label)
                self.assertEqual(form.fields[name].widget.input_type, "date")

    def test_date_filters(self):
        """Convert ISO dates to date objects and allow either bound alone."""
        start = date(2025, 5, 1)
        end = date(2025, 5, 31)

        for lower, upper in ((start, end), (start, None), (None, end)):
            with self.subTest(date_from=lower, date_to=upper):
                form = DataForm(
                    data={
                        "date_from": lower.isoformat() if lower else "",
                        "date_to": upper.isoformat() if upper else "",
                    }
                )

                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["date_from"], lower)
                self.assertEqual(form.cleaned_data["date_to"], upper)

    def test_invalid_dates(self):
        """Report an invalid calendar date on the corresponding field."""
        for name in ("date_from", "date_to"):
            with self.subTest(field=name):
                form = DataForm(data={name: "2025-02-30"})

                self.assertFalse(form.is_valid())
                self.assertTrue(form.has_error(name, code="invalid"))

    def test_checkbox_fields(self):
        """Display the three multiple-choice fields as labeled checkbox groups."""
        form = DataForm()

        for name, label in (
            ("waterbody_types", "Typ vodní plochy"),
            ("projects", "Projekt"),
            ("columns", "Zobrazená pole"),
        ):
            with self.subTest(field=name):
                self.assertEqual(form[name].label, label)
                self.assertIsInstance(
                    form.fields[name].widget, forms.CheckboxSelectMultiple
                )

    def test_default_columns(self):
        """Offer all five base columns in order and select them initially."""
        form = DataForm()
        columns = [
            ("original_id", "Vzorek"),
            ("sampling_date", "Datum odběru"),
            ("reference_code", "Odběr"),
            ("locality", "Lokalita"),
            ("sampling_site", "Místo odběru"),
        ]

        self.assertEqual(list(form.fields["columns"].choices), columns)
        self.assertEqual(form["columns"].value(), [name for name, _ in columns])

    def test_selected_columns(self):
        """Keep only the base columns selected by the user."""
        columns = ["original_id", "locality"]
        form = DataForm(data={"columns": columns})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["columns"], columns)

    def test_invalid_column(self):
        """Reject an unknown column even when a valid one is also selected."""
        form = DataForm(data={"columns": ["original_id", "unknown"]})

        self.assertFalse(form.is_valid())
        self.assertTrue(form.has_error("columns", code="invalid_choice"))


class DataFormRecordTests(TestCase):
    """Check project and water body type selections against current records."""

    @classmethod
    def setUpTestData(cls):
        """Create projects and water body types in reverse alphabetical order."""
        provider = GrantProvider.objects.create(
            abbreviation="TP", name="Testovací poskytovatel"
        )
        cls.water_project = Project.objects.create(
            abbreviation="VODY",
            name="Výzkum vod",
            grant_provider=provider,
            code="LIM-001",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
        )
        cls.floodplain_project = Project.objects.create(
            abbreviation="NIVY",
            name="Obnova niv",
            grant_provider=provider,
            code="LIM-002",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
        )
        cls.pond = WaterbodyType.objects.create(name="Rybník")
        cls.lake = WaterbodyType.objects.create(name="Jezero")
        cls.selection = {
            "projects": [str(cls.water_project.pk), str(cls.floodplain_project.pk)],
            "waterbody_types": [str(cls.pond.pk), str(cls.lake.pk)],
        }

    def test_filter_choices(self):
        """List projects and water body types alphabetically by name."""
        form = DataForm()

        self.assertEqual(
            list(form.fields["projects"].queryset),
            [self.floodplain_project, self.water_project],
        )
        self.assertEqual(
            list(form.fields["waterbody_types"].queryset), [self.lake, self.pond]
        )

    def test_multiple_selections(self):
        """Resolve multiple submitted UUID strings to the corresponding records."""
        form = DataForm(data=self.selection)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertCountEqual(
            form.cleaned_data["projects"],
            [self.water_project, self.floodplain_project],
        )
        self.assertCountEqual(
            form.cleaned_data["waterbody_types"], [self.pond, self.lake]
        )

    def test_partly_deleted_selection(self):
        """Keep the surviving records when part of a saved selection is deleted."""
        self.water_project.delete()
        self.pond.delete()
        form = DataForm(data=self.selection)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(
            list(form.cleaned_data["projects"]), [self.floodplain_project]
        )
        self.assertEqual(list(form.cleaned_data["waterbody_types"]), [self.lake])

    def test_deleted_selection(self):
        """Return empty filters when every selected record has been deleted."""
        data = {
            "projects": [str(self.water_project.pk)],
            "waterbody_types": [str(self.pond.pk)],
        }
        self.water_project.delete()
        self.pond.delete()
        form = DataForm(data=data)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(list(form.cleaned_data["projects"]), [])
        self.assertEqual(list(form.cleaned_data["waterbody_types"]), [])

    def test_invalid_record_ids(self):
        """Report malformed UUIDs on the corresponding record filter."""
        for name in ("projects", "waterbody_types"):
            with self.subTest(field=name):
                form = DataForm(data={name: ["invalid-uuid"]})

                self.assertFalse(form.is_valid())
                self.assertTrue(form.has_error(name))


class DataFormParameterTests(TestCase):
    """Check how the form builds and processes dynamic parameter fields."""

    @classmethod
    def setUpTestData(cls):
        """Create parameters with and without a unit in reverse name order."""
        cls.temperature = Parameter.objects.create(name="Teplota vody", unit="°C")
        cls.color = Parameter.objects.create(name="Barva")
        cls.temperature_key = f"parameter_{cls.temperature.pk}"
        cls.color_key = f"parameter_{cls.color.pk}"

    def test_parameter_fields(self):
        """Build optional checkboxes in name order with units where available."""
        form = DataForm()
        keys = [name for name in form.fields if name.startswith("parameter_")]

        self.assertEqual(keys, [self.color_key, self.temperature_key])
        self.assertEqual(form[self.color_key].label, "Barva")
        self.assertEqual(form[self.temperature_key].label, "Teplota vody [°C]")
        for key in keys:
            with self.subTest(field=key):
                field = form.fields[key]
                self.assertIsInstance(field.widget, forms.CheckboxInput)
                self.assertFalse(field.required)
                self.assertEqual(field.label_suffix, "")

    def test_parameter_selection(self):
        """Read a checked parameter as true and an omitted one as false."""
        form = DataForm(data={self.temperature_key: "on"})

        self.assertTrue(form.is_valid(), form.errors)
        self.assertIs(form.cleaned_data[self.temperature_key], True)
        self.assertIs(form.cleaned_data[self.color_key], False)

    def test_new_parameter(self):
        """Include a newly created parameter only in subsequent form instances."""
        original_form = DataForm()
        parameter = Parameter.objects.create(name="Fosfor", unit="mg/l")
        key = f"parameter_{parameter.pk}"
        new_form = DataForm()

        self.assertNotIn(key, original_form.fields)
        self.assertIn(key, new_form.fields)

    def test_deleted_parameter(self):
        """Ignore a deleted parameter while restoring the remaining selection."""
        data = {self.temperature_key: True, self.color_key: True}
        self.temperature.delete()
        form = DataForm(data=data)

        self.assertTrue(form.is_valid(), form.errors)
        self.assertNotIn(self.temperature_key, form.fields)
        self.assertNotIn(self.temperature_key, form.cleaned_data)
        self.assertIs(form.cleaned_data[self.color_key], True)
