from django.urls import path

from .views import DataListView, ExportView

app_name = "data"

urlpatterns = [
    path("", DataListView.as_view(), name="list"),
    path("export/", ExportView.as_view(), name="export"),
]
