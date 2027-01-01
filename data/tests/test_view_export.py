from datetime import date
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.http import HttpResponse
from django.test import RequestFactory, TestCase
from django.urls import reverse
from django.utils.translation import override

from .. import views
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

User = get_user_model()


class ExportViewTests(TestCase):
    """Check export requests and the data passed to the file exporter."""

    @classmethod
    def setUpTestData(cls):
        """Create two samples on different dates for filtering and ordering."""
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

    def setUp(self):
        """Read the available formats and capture calls to the exporter."""
        self.factory = RequestFactory()
        self.labels = dict(DataForm.COLUMNS)
        choices = ExportForm().fields["format"].choices
        self.formats = [value for value, _ in choices if value]
        self.file_format = self.formats[0]
        self.exporter = self.enterContext(patch.object(views, "Exporter"))
        self.file_response = HttpResponse(b"exported data")
        self.exporter.return_value.get_response.return_value = self.file_response

    def get_export(self, **params):
        """Send an authenticated GET request directly to the export view."""
        request = self.factory.get("/export/", params)
        request.user = self.user
        return views.ExportView.as_view()(request)

    def export_selection(self, data, **params):
        """Save the user's selection and request its export by ID."""
        selection = Selection.objects.create(user=self.user, data=data)
        return self.get_export(format=self.file_format, s=str(selection.pk), **params)

    def assert_default_export(self, **params):
        """Check that the default columns and both samples are exported."""
        response = self.get_export(format=self.file_format, **params)

        self.assertIs(response, self.file_response)
        self.exporter.assert_called_once()
        headers, rows, file_format = self.exporter.call_args.args
        self.assertEqual(headers, list(self.labels.values()))
        self.assertEqual(file_format, self.file_format)
        id_column = list(self.labels).index("original_id")
        self.assertEqual([row[id_column] for row in rows], [2, 1])

    def test_missing_format(self):
        """Redirect to the sample list when the format is missing."""
        response = self.get_export()

        self.assertRedirects(
            response, reverse("data:list"), fetch_redirect_response=False
        )
        self.exporter.assert_not_called()

    def test_invalid_format(self):
        """Reject an unsupported format before creating an exporter."""
        response = self.get_export(format="unsupported-format")

        self.assertRedirects(
            response, reverse("data:list"), fetch_redirect_response=False
        )
        self.exporter.assert_not_called()

    def test_post_not_allowed(self):
        """Reject POST requests without generating a file."""
        request = self.factory.post("/export/", {"format": self.file_format})
        request.user = self.user
        response = views.ExportView.as_view()(request)

        self.assertEqual(response.status_code, 405)
        self.exporter.assert_not_called()

    def test_supported_formats(self):
        """Pass each supported format to the exporter and return its response."""
        selection = Selection.objects.create(
            user=self.user, data={"columns": ["original_id"]}
        )
        for file_format in self.formats:
            with self.subTest(file_format=file_format):
                self.exporter.reset_mock()
                response = self.get_export(format=file_format, s=str(selection.pk))

                self.exporter.assert_called_once_with(
                    [self.labels["original_id"]], [[2], [1]], file_format
                )
                self.exporter.return_value.get_response.assert_called_once_with()
                self.assertIs(response, self.file_response)

    def test_default_export(self):
        """Export all samples without creating a saved selection."""
        self.assert_default_export()
        self.assertFalse(Selection.objects.exists())

    def test_invalid_selection(self):
        """Fall back to the default export for a malformed selection ID."""
        self.assert_default_export(s="invalid-uuid")

    def test_another_users_selection(self):
        """Ignore filters and columns saved by another user."""
        other_user = User.objects.create_user(username="petr.novak")
        selection = Selection.objects.create(
            user=other_user,
            data={"date_from": "2025-05-01", "columns": ["locality"]},
        )
        self.assert_default_export(s=str(selection.pk))

    def test_saved_selection(self):
        """Apply the saved date filter and export only the selected column."""
        self.export_selection(
            {"date_from": "2025-05-01", "columns": ["reference_code"]}
        )

        self.exporter.assert_called_once_with(
            [self.labels["reference_code"]], [["TER-002"]], self.file_format
        )

    def test_empty_results(self):
        """Keep the selected header when no sample matches the filter."""
        self.export_selection(
            {"date_from": "2026-01-01", "columns": ["original_id"]}
        )

        self.exporter.assert_called_once_with(
            [self.labels["original_id"]], [], self.file_format
        )

    def test_export_all_matching_samples(self):
        """Export all 51 matching samples even when page two is requested."""
        Sample.objects.bulk_create(
            [
                Sample(
                    original_id=number,
                    sampling=self.later_event,
                    locality=self.locality,
                    sampling_site="Výpusť",
                )
                for number in range(3, 53)
            ]
        )
        self.export_selection(
            {"date_from": "2025-05-01", "columns": ["original_id"]}, page=2
        )

        self.exporter.assert_called_once_with(
            [self.labels["original_id"]],
            [[number] for number in range(2, 53)],
            self.file_format,
        )

    @override("cs")
    def test_export_dates_and_measurements(self):
        """Keep dates and numbers unlocalized and preserve comparison operators."""
        parameter = Parameter.objects.create(name="Fosfor", unit="mg/l")
        key = f"parameter_{parameter.pk}"
        Measurement.objects.create(
            sample=self.later, parameter=parameter, operator="=", value=1.5
        )
        Measurement.objects.create(
            sample=self.earlier, parameter=parameter, operator="<", value=0.25
        )
        self.export_selection({"columns": ["sampling_date"], key: True})

        self.exporter.assert_called_once_with(
            [self.labels["sampling_date"], DataForm().fields[key].label],
            [[date(2025, 5, 7), 1.5], [date(2025, 4, 10), "< 0.25"]],
            self.file_format,
        )
