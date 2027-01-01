from django.test import SimpleTestCase
from django.urls import Resolver404, resolve, reverse

from .. import urls
from ..views import DataListView, ExportView


class DataURLTests(SimpleTestCase):
    """Check local paths and namespaced view mappings for the data app."""

    def test_list_path(self):
        """Build the sample list URL at the root of the data app."""
        self.assertEqual(reverse("list", urlconf=urls), "/")

    def test_export_path(self):
        """Build the export URL with the expected path and trailing slash."""
        self.assertEqual(reverse("export", urlconf=urls), "/export/")

    def test_list_view(self):
        """Resolve the project's data:list URL to DataListView."""
        match = resolve(reverse("data:list"))

        self.assertEqual(match.view_name, "data:list")
        self.assertIs(match.func.view_class, DataListView)

    def test_export_view(self):
        """Resolve the project's data:export URL to ExportView."""
        match = resolve(reverse("data:export"))

        self.assertEqual(match.view_name, "data:export")
        self.assertIs(match.func.view_class, ExportView)

    def test_export_without_trailing_slash(self):
        """Reject the slashless export path before any middleware redirect."""
        with self.assertRaises(Resolver404):
            resolve("/export", urlconf=urls)

    def test_unknown_path(self):
        """Raise Resolver404 for an unknown path in the data app."""
        with self.assertRaises(Resolver404):
            resolve("/unknown/", urlconf=urls)
