from django.test import SimpleTestCase

from ..forms import ExportForm


class ExportFormTests(SimpleTestCase):
    """Check the export format choices, default selection, and validation."""

    def test_format_label(self):
        """Display the Czech label for the file format field."""
        form = ExportForm()

        self.assertEqual(form["format"].label, "Formát souboru")

    def test_format_choices(self):
        """Offer CSV, JSON, and XLSX with the expected values and labels."""
        form = ExportForm()

        self.assertEqual(
            list(form.fields["format"].choices),
            [("csv", "CSV"), ("json", "JSON"), ("xlsx", "XLSX")],
        )

    def test_default_format(self):
        """Select XLSX when the form is first displayed."""
        form = ExportForm()

        self.assertEqual(form["format"].value(), "xlsx")

    def test_valid_formats(self):
        """Accept each supported format and preserve its submitted value."""
        for file_format in ("csv", "json", "xlsx"):
            with self.subTest(file_format=file_format):
                form = ExportForm(data={"format": file_format})

                self.assertTrue(form.is_valid(), form.errors)
                self.assertEqual(form.cleaned_data["format"], file_format)

    def test_required_format(self):
        """Reject missing and empty values instead of using the initial format."""
        for data in ({}, {"format": ""}):
            with self.subTest(data=data):
                form = ExportForm(data=data)

                self.assertFalse(form.is_valid())
                self.assertTrue(form.has_error("format", code="required"))

    def test_invalid_format(self):
        """Reject unsupported formats and uppercase display labels."""
        for file_format in ("pdf", "xls", "XLSX"):
            with self.subTest(file_format=file_format):
                form = ExportForm(data={"format": file_format})

                self.assertFalse(form.is_valid())
                self.assertTrue(form.has_error("format", code="invalid_choice"))
