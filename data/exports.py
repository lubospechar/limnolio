import csv
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


# Writes table data to a downloadable file of the given format.
class Exporter:
    CONTENT_TYPES = {
        "csv": "text/csv; charset=utf-8",
        "json": "application/json",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }

    def __init__(self, columns, rows, file_format):
        self.columns = columns
        self.rows = rows
        self.file_format = file_format

    def get_response(self):
        response = HttpResponse(content_type=self.CONTENT_TYPES[self.file_format])
        timestamp = timezone.localtime().strftime("%Y-%m-%d_%H-%M-%S")
        filename = f"export_limnolio_{timestamp}.{self.file_format}"
        response["Content-Disposition"] = f'attachment; filename="{filename}"'
        # Calls write_csv, write_json or write_xlsx.
        getattr(self, f"write_{self.file_format}")(response)
        return response

    def write_csv(self, file):
        writer = csv.writer(file)
        writer.writerow(self.columns)
        writer.writerows(self.rows)

    def write_json(self, file):
        data = [dict(zip(self.columns, row)) for row in self.rows]
        json.dump(data, file, cls=DjangoJSONEncoder, ensure_ascii=False)

    def write_xlsx(self, file):
        workbook = Workbook(write_only=True)
        sheet = workbook.create_sheet("Data")

        # Column widths by the longest value, 255 is the Excel limit.
        for index, values in enumerate(zip(self.columns, *self.rows), start=1):
            width = max(len(str(value)) for value in values) + 3
            sheet.column_dimensions[get_column_letter(index)].width = min(width, 255)

        header = []
        for column in self.columns:
            cell = WriteOnlyCell(sheet, value=column)
            cell.font = Font(bold=True, color="FFFFFF")
            cell.fill = PatternFill("solid", fgColor="0A6A7C")
            header.append(cell)
        sheet.append(header)

        for row in self.rows:
            sheet.append(row)
        workbook.save(file)
