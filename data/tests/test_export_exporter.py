import csv
import json
from datetime import UTC, date, datetime
from io import BytesIO, StringIO
from unittest.mock import patch

from django.test import SimpleTestCase
from django.utils import timezone
from openpyxl import load_workbook

from ..exports import Exporter


class ExporterTests(SimpleTestCase):
    """Check download headers and the contents of CSV, JSON, and XLSX files."""

    def setUp(self):
        """Prepare samples with dates, Czech text, numbers, and a missing value."""
        self.columns = ["Vzorek", "Datum odběru", "Lokalita", "Fosfor [mg/l]", "pH"]
        self.locality = 'Rybník "Černý",\npřítok'
        self.rows = [
            [1, date(2025, 5, 7), self.locality, 1.5, ""],
            [2, date(2025, 5, 8), "Žďár", "< 0.25", 7.2],
        ]

    def get_sheet(self, columns, rows):
        """Open the exported workbook and return its only worksheet."""
        response = Exporter(columns, rows, "xlsx").get_response()
        workbook = load_workbook(BytesIO(response.content))
        self.addCleanup(workbook.close)
        self.assertEqual(workbook.sheetnames, ["Data"])
        return workbook["Data"]

    @timezone.override("Europe/Prague")
    def test_response_headers(self):
        """Use the correct MIME type, local timestamp, and file extension."""
        content_types = {
            "csv": "text/csv; charset=utf-8",
            "json": "application/json",
            "xlsx": (
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ),
        }
        now = datetime(2025, 1, 31, 23, 4, 5, tzinfo=UTC)

        for file_format, content_type in content_types.items():
            with self.subTest(file_format=file_format):
                exporter = Exporter(self.columns, self.rows, file_format)
                with patch.object(timezone, "now", return_value=now):
                    response = exporter.get_response()

                filename = f"export_limnolio_2025-02-01_00-04-05.{file_format}"
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], content_type)
                self.assertEqual(
                    response["Content-Disposition"],
                    f'attachment; filename="{filename}"',
                )

    def test_unsupported_format(self):
        """Raise KeyError when an unsupported format reaches the exporter."""
        with self.assertRaises(KeyError):
            Exporter(self.columns, self.rows, "pdf").get_response()

    def test_csv_data(self):
        """Preserve column order, Unicode, commas, quotes, and embedded newlines."""
        response = Exporter(self.columns, self.rows, "csv").get_response()
        stream = StringIO(response.content.decode("utf-8"), newline="")

        self.assertEqual(
            list(csv.reader(stream)),
            [
                self.columns,
                ["1", "2025-05-07", self.locality, "1.5", ""],
                ["2", "2025-05-08", "Žďár", "< 0.25", "7.2"],
            ],
        )

    def test_csv_without_rows(self):
        """Keep the CSV header when there are no samples."""
        response = Exporter(self.columns, [], "csv").get_response()
        stream = StringIO(response.content.decode("utf-8"), newline="")

        self.assertEqual(list(csv.reader(stream)), [self.columns])

    def test_json_data(self):
        """Map columns to values and preserve ISO dates, numbers, and Unicode."""
        response = Exporter(self.columns, self.rows, "json").get_response()
        text = response.content.decode("utf-8")

        self.assertIn("Žďár", text)
        self.assertEqual(
            json.loads(text),
            [
                {
                    "Vzorek": 1,
                    "Datum odběru": "2025-05-07",
                    "Lokalita": self.locality,
                    "Fosfor [mg/l]": 1.5,
                    "pH": "",
                },
                {
                    "Vzorek": 2,
                    "Datum odběru": "2025-05-08",
                    "Lokalita": "Žďár",
                    "Fosfor [mg/l]": "< 0.25",
                    "pH": 7.2,
                },
            ],
        )

    def test_json_without_rows(self):
        """Return an empty JSON array when there are no samples."""
        response = Exporter(self.columns, [], "json").get_response()

        self.assertEqual(json.loads(response.content), [])

    def test_xlsx_data(self):
        """Preserve Excel dates, numeric values, comparison text, and blank cells."""
        sheet = self.get_sheet(self.columns, self.rows)

        self.assertEqual(
            list(sheet.values),
            [
                tuple(self.columns),
                (1, datetime(2025, 5, 7), self.locality, 1.5, None),
                (2, datetime(2025, 5, 8), "Žďár", "< 0.25", 7.2),
            ],
        )

    def test_xlsx_without_rows(self):
        """Keep the Excel header when there are no samples."""
        sheet = self.get_sheet(self.columns, [])

        self.assertEqual(list(sheet.values), [tuple(self.columns)])

    def test_xlsx_header_style(self):
        """Use bold white text and a solid teal background in every header cell."""
        sheet = self.get_sheet(self.columns, self.rows)

        for cell in sheet[1]:
            with self.subTest(cell=cell.coordinate):
                self.assertTrue(cell.font.bold)
                self.assertEqual(cell.font.color.rgb[-6:], "FFFFFF")
                self.assertEqual(cell.fill.patternType, "solid")
                self.assertEqual(cell.fill.fgColor.rgb[-6:], "0A6A7C")

    def test_xlsx_column_widths(self):
        """Add three characters to the longest header or value in each column."""
        sheet = self.get_sheet(
            ["Kód", "Lokalita"], [["A", "Jih"], ["ABCDEF", "Sever"]]
        )

        self.assertEqual(sheet.column_dimensions["A"].width, 9)
        self.assertEqual(sheet.column_dimensions["B"].width, 11)

    def test_xlsx_column_width_limit(self):
        """Cap the column width at 255 without truncating the cell value."""
        value = "A" * 300
        sheet = self.get_sheet(["Popis"], [[value]])

        self.assertEqual(sheet.column_dimensions["A"].width, 255)
        self.assertEqual(sheet["A2"].value, value)

    def test_xlsx_columns_after_z(self):
        """Write values and column widths correctly beyond column Z."""
        columns = [f"P{number}" for number in range(1, 28)]
        sheet = self.get_sheet(columns, [list(range(1, 28))])

        self.assertEqual(sheet["AA1"].value, "P27")
        self.assertEqual(sheet["AA2"].value, 27)
        self.assertEqual(sheet.column_dimensions["AA"].width, 6)
