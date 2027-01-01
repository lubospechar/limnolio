from datetime import date

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils.formats import localize
from django.utils.translation import override

from ..forms import DataForm, ExportForm
from ..models import (
    Locality,
    Measurement,
    Parameter,
    Sample,
    Sampling,
    Selection,
    WaterbodyType,
)
from ..views import DataListView

User = get_user_model()


class DataListViewTests(TestCase):
    """Check the sample list, saved selections, pagination, and display formats."""

    @classmethod
    def setUpTestData(cls):
        """Create two samples on different dates and one measured parameter."""
        cls.user = User.objects.create_user(username="jana.novakova")
        cls.locality = Locality.objects.create(
            name="Horní rybník",
            waterbody_type=WaterbodyType.objects.create(name="Rybník"),
        )
        earlier_event = Sampling.objects.create(
            sampling_date=date(2025, 4, 10),
            reference_code="TER-001",
        )
        cls.later_event = Sampling.objects.create(
            sampling_date=date(2025, 5, 7),
            reference_code="TER-002",
        )
        cls.earlier = Sample.objects.create(
            original_id=1,
            sampling=earlier_event,
            locality=cls.locality,
            sampling_site="Přítok",
        )
        cls.later = Sample.objects.create(
            original_id=2,
            sampling=cls.later_event,
            locality=cls.locality,
            sampling_site="Výpusť",
        )
        parameter = Parameter.objects.create(name="Fosfor", unit="mg/l")
        cls.parameter_key = f"parameter_{parameter.pk}"
        Measurement.objects.create(
            sample=cls.later,
            parameter=parameter,
            operator="<",
            value=0.25,
        )

    def setUp(self):
        """Sign in as the owner of the list selections."""
        self.client.force_login(self.user)
        self.url = reverse("data:list")

    def test_default_get(self):
        """Render the list template with both samples and two unbound forms."""
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "data/list.html")
        context = response.context
        self.assertIsInstance(context["form"], DataForm)
        self.assertFalse(context["form"].is_bound)
        self.assertIsInstance(context["export_form"], ExportForm)
        self.assertFalse(context["export_form"].is_bound)
        self.assertEqual(list(context["samples"]), [self.later, self.earlier])
        self.assertFalse(context["is_paginated"])
        self.assertFalse(Selection.objects.exists())

    def test_default_columns_and_rows(self):
        """Align the default column labels and cells with the form definition."""
        response = self.client.get(self.url)
        context = response.context
        columns = list(context["form"].COLUMNS)
        self.assertEqual(list(context["columns"]), [label for _, label in columns])

        expected = {
            "original_id": 2,
            "sampling_date": "7. 5. 2025",
            "reference_code": "TER-002",
            "locality": "Horní rybník",
            "sampling_site": "Výpusť",
        }
        self.assertEqual(len(context["rows"]), 2)
        self.assertEqual(context["rows"][0], [expected[name] for name, _ in columns])

    def test_get_saved_selection(self):
        """Restore the user's date filter and selected column from the URL."""
        selection = Selection.objects.create(
            user=self.user,
            data={"date_from": "2025-05-01", "columns": ["sampling_date"]},
        )
        response = self.client.get(self.url, {"s": str(selection.pk)})

        self.assertEqual(response.status_code, 200)
        context = response.context
        form = context["form"]
        self.assertTrue(form.is_bound)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.data, selection.data)
        self.assertEqual(list(context["samples"]), [self.later])
        labels = dict(form.COLUMNS)
        self.assertEqual(list(context["columns"]), [labels["sampling_date"]])
        self.assertEqual(context["rows"], [["7. 5. 2025"]])
        self.assertEqual(Selection.objects.count(), 1)

    def test_get_another_users_selection(self):
        """Show the default list when the selection belongs to another user."""
        other_user = User.objects.create_user(username="petr.novak")
        selection = Selection.objects.create(
            user=other_user,
            data={"date_from": "2025-05-01", "columns": ["original_id"]},
        )
        response = self.client.get(self.url, {"s": str(selection.pk)})

        self.assertEqual(response.status_code, 200)
        context = response.context
        self.assertFalse(context["form"].is_bound)
        self.assertEqual(list(context["samples"]), [self.later, self.earlier])
        self.assertEqual(
            list(context["columns"]), [label for _, label in context["form"].COLUMNS]
        )

    def test_empty_results(self):
        """Keep the selected header when the filter matches no samples."""
        selection = Selection.objects.create(
            user=self.user,
            data={"date_from": "2026-01-01", "columns": ["original_id"]},
        )
        response = self.client.get(self.url, {"s": str(selection.pk)})

        self.assertEqual(response.status_code, 200)
        context = response.context
        self.assertEqual(list(context["samples"]), [])
        self.assertEqual(context["rows"], [])
        labels = dict(context["form"].COLUMNS)
        self.assertEqual(list(context["columns"]), [labels["original_id"]])
        self.assertFalse(context["is_paginated"])

    def test_pagination(self):
        """Limit both samples and rows to the requested page of 50 results."""
        Sample.objects.bulk_create(
            [
                Sample(
                    original_id=number,
                    sampling=self.later_event,
                    locality=self.locality,
                    sampling_site="Výpusť",
                )
                for number in range(3, 52)
            ]
        )
        selection = Selection.objects.create(
            user=self.user, data={"columns": ["original_id"]}
        )

        for page, expected_ids in ((1, list(range(2, 52))), (2, [1])):
            with self.subTest(page=page):
                response = self.client.get(
                    self.url, {"s": str(selection.pk), "page": page}
                )
                self.assertEqual(response.status_code, 200)
                context = response.context
                self.assertTrue(context["is_paginated"])
                self.assertEqual(context["paginator"].per_page, 50)
                self.assertEqual(context["paginator"].count, 51)
                self.assertEqual(context["paginator"].num_pages, 2)
                self.assertEqual(context["page_obj"].number, page)
                self.assertEqual(
                    [sample.original_id for sample in context["samples"]], expected_ids
                )
                self.assertEqual(
                    context["rows"], [[number] for number in expected_ids]
                )

    def test_out_of_range_page(self):
        """Return HTTP 404 when the requested page does not exist."""
        response = self.client.get(self.url, {"page": 2})
        self.assertEqual(response.status_code, 404)

    def test_invalid_post(self):
        """Keep invalid input and form errors without saving a selection."""
        response = self.client.post(
            self.url, {"date_from": "invalid-date", "columns": ["original_id"]}
        )

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "data/list.html")
        form = response.context["form"]
        self.assertTrue(form.is_bound)
        self.assertTrue(form.has_error("date_from"))
        self.assertEqual(form["date_from"].data, "invalid-date")
        self.assertEqual(list(response.context["samples"]), [self.later, self.earlier])
        self.assertFalse(Selection.objects.exists())

    def test_empty_post(self):
        """Redirect to the plain list URL without saving an empty selection."""
        response = self.client.post(self.url, {})

        self.assertRedirects(response, self.url, fetch_redirect_response=False)
        self.assertFalse(Selection.objects.exists())

    def test_valid_post_saves_selection(self):
        """Save raw dates and all selected columns, omitting empty fields."""
        data = {
            "date_from": "2025-05-01",
            "date_to": "",
            "columns": ["original_id", "locality"],
        }
        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 302)
        selection = Selection.objects.get()
        self.assertEqual(selection.user, self.user)
        self.assertEqual(
            selection.data,
            {"date_from": "2025-05-01", "columns": ["original_id", "locality"]},
        )
        self.assertRedirects(
            response, f"{self.url}?s={selection.pk}", fetch_redirect_response=False
        )

    def test_post_redirect_restores_parameter(self):
        """Show the selected parameter and its formatted value after redirect."""
        response = self.client.post(
            self.url,
            {
                "date_from": "2025-05-01",
                "columns": ["original_id"],
                self.parameter_key: "on",
            },
            follow=True,
        )

        selection = Selection.objects.get(user=self.user)
        self.assertEqual(
            response.redirect_chain, [(f"{self.url}?s={selection.pk}", 302)]
        )
        self.assertEqual(response.status_code, 200)
        context = response.context
        form = context["form"]
        self.assertTrue(form.is_valid(), form.errors)
        self.assertTrue(form.cleaned_data[self.parameter_key])
        labels = dict(form.COLUMNS)
        self.assertEqual(
            list(context["columns"]),
            [labels["original_id"], form.fields[self.parameter_key].label],
        )
        self.assertEqual(context["rows"], [[2, f"< {localize(0.25)}"]])

    def test_format_date(self):
        """Display day and month without leading zeros and a four-digit year."""
        view = DataListView()
        self.assertEqual(view.format_date(date(2025, 5, 7)), "7. 5. 2025")

    def test_format_number(self):
        """Use a Czech decimal comma and an English decimal point."""
        view = DataListView()
        for language, expected in (("cs", "12,5"), ("en", "12.5")):
            with self.subTest(language=language), override(language):
                self.assertEqual(view.format_number(12.5), expected)
