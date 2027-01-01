import csv
import json

from django.core.serializers.json import DjangoJSONEncoder
from django.http import HttpResponse
from openpyxl import Workbook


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
        response["Content-Disposition"] = (
            f'attachment; filename="data.{self.file_format}"'
        )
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
        sheet.append(self.columns)
        for row in self.rows:
            sheet.append(row)
        workbook.save(file)

