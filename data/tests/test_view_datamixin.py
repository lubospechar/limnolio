import uuid
from datetime import date
from unittest.mock import Mock

from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase

from ..forms import DataForm
from ..models import (
    GrantProvider,
    Locality,
    Measurement,
    Parameter,
    Project,
    Sample,
    Sampling,
    Selection,
    WaterbodyType,
)
from ..views import DataMixin

User = get_user_model()


class DataMixinFormTests(TestCase):
    """Check how DataMixin restores a user's saved selection."""

    @classmethod
    def setUpTestData(cls):
        """Save a selection owned by one of two users."""
        cls.owner = User.objects.create_user(username="jana.novakova")
        cls.other_user = User.objects.create_user(username="petr.novak")
        cls.selection = Selection.objects.create(
            user=cls.owner,
            data={"columns": ["original_id", "locality"], "date_from": "2025-05-01"},
        )

    def get_form(self, user, **params):
        """Call the mixin directly with a GET request for the given user."""
        mixin = DataMixin()
        mixin.request = RequestFactory().get("/", params)
        mixin.request.user = user
        return mixin.get_form()

    def test_own_selection(self):
        """Bind the saved data when the selection belongs to the current user."""
        form = self.get_form(self.owner, s=str(self.selection.pk))

        self.assertIsInstance(form, DataForm)
        self.assertTrue(form.is_bound)
        self.assertEqual(form.data, self.selection.data)

    def test_missing_selection(self):
        """Return an unbound form when the request contains no selection ID."""
        form = self.get_form(self.owner)

        self.assertIsInstance(form, DataForm)
        self.assertFalse(form.is_bound)

    def test_invalid_selection(self):
        """Fall back to an unbound form for empty, malformed, or unknown IDs."""
        for selection_id in ("", "invalid-uuid", str(uuid.uuid4())):
            with self.subTest(selection_id=selection_id):
                form = self.get_form(self.owner, s=selection_id)
                self.assertIsInstance(form, DataForm)
                self.assertFalse(form.is_bound)

    def test_another_users_selection(self):
        """Keep another user's saved data out of the returned form."""
        form = self.get_form(self.other_user, s=str(self.selection.pk))

        self.assertIsInstance(form, DataForm)
        self.assertFalse(form.is_bound)
        self.assertFalse(form.data)


class DataMixinColumnTests(SimpleTestCase):
    """Check column selection and ordering independently of form validation."""

    def setUp(self):
        """Supply base columns, parameter labels, and an unrelated filter."""
        self.mixin = DataMixin()
        self.form = Mock(spec=DataForm)
        self.mixin.form = self.form
        self.form.is_valid.return_value = True
        self.form.COLUMNS = (
            ("original_id", "ID"),
            ("sampling_date", "Date"),
            ("locality", "Locality"),
        )
        self.form.fields = {
            "date_from": Mock(label="From"),
            "parameter_ph": Mock(label="pH"),
            "parameter_oxygen": Mock(label="Oxygen [mg/l]"),
            "parameter_temperature": Mock(label="Temperature [°C]"),
        }
        self.form.cleaned_data = {
            "date_from": date(2025, 5, 1),
            "columns": [],
            "parameter_ph": False,
            "parameter_oxygen": False,
            "parameter_temperature": False,
        }

    def test_invalid_form_columns(self):
        """Use all base columns and ignore partial choices on an invalid form."""
        self.form.is_valid.return_value = False
        self.form.cleaned_data["columns"] = ["locality"]
        self.form.cleaned_data["parameter_ph"] = True

        self.assertEqual(
            list(self.mixin.get_columns().items()), list(self.form.COLUMNS)
        )

    def test_empty_column_selection(self):
        """Restore all base columns when no column or parameter is selected."""
        self.assertEqual(
            list(self.mixin.get_columns().items()), list(self.form.COLUMNS)
        )

    def test_selected_column_order(self):
        """Keep base columns in definition order, then append selected parameters."""
        self.form.cleaned_data["columns"] = ["locality", "original_id"]
        self.form.cleaned_data["parameter_temperature"] = True
        self.form.cleaned_data["parameter_ph"] = True

        self.assertEqual(
            list(self.mixin.get_columns().items()),
            [
                ("original_id", "ID"),
                ("locality", "Locality"),
                ("parameter_ph", "pH"),
                ("parameter_temperature", "Temperature [°C]"),
            ],
        )

    def test_parameters_only(self):
        """Allow a parameter alone without adding base columns or filter labels."""
        self.form.cleaned_data["parameter_oxygen"] = True

        self.assertEqual(
            self.mixin.get_columns(), {"parameter_oxygen": "Oxygen [mg/l]"}
        )


class DataMixinSampleTests(TestCase):
    """Check sample filtering, related data loading, and row construction."""

    @classmethod
    def setUpTestData(cls):
        """Create samples that distinguish each filter, including a date tie."""
        provider = GrantProvider.objects.create(
            abbreviation="TP", name="Testovací poskytovatel"
        )
        cls.project = Project.objects.create(
            abbreviation="NIVY",
            name="Obnova niv",
            grant_provider=provider,
            code="LIM-001",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
        )
        cls.other_project = Project.objects.create(
            abbreviation="VODY",
            name="Výzkum vod",
            grant_provider=provider,
            code="LIM-002",
            start_date=date(2025, 1, 1),
            end_date=date(2025, 12, 31),
        )
        cls.pond_type = WaterbodyType.objects.create(name="Rybník")
        cls.pool_type = WaterbodyType.objects.create(name="Tůň")
        pond = Locality.objects.create(
            name="Horní rybník", waterbody_type=cls.pond_type
        )
        pool = Locality.objects.create(name="Lesní tůň", waterbody_type=cls.pool_type)

        for original_id, month, project, locality in (
            (1, 4, cls.project, pond),
            (4, 5, cls.project, pond),
            (2, 5, cls.project, pool),
            (3, 5, cls.other_project, pond),
            (5, 6, cls.project, pond),
            (6, 6, None, pool),
        ):
            sampling = Sampling.objects.create(
                project=project,
                sampling_date=date(2025, month, 1),
                reference_code=f"TER-{original_id}",
            )
            Sample.objects.create(
                original_id=original_id,
                sampling=sampling,
                locality=locality,
                sampling_site="Přítok",
            )

        cls.sample = Sample.objects.get(original_id=4)
        cls.unmeasured = Sample.objects.get(original_id=2)
        temperature = Parameter.objects.create(name="Teplota vody", unit="°C")
        phosphorus = Parameter.objects.create(name="Fosfor", unit="mg/l")
        oxygen = Parameter.objects.create(name="Kyslík", unit="mg/l")
        cls.temperature_key = f"parameter_{temperature.pk}"
        cls.phosphorus_key = f"parameter_{phosphorus.pk}"
        cls.oxygen_key = f"parameter_{oxygen.pk}"

        for parameter, operator, value in (
            (temperature, "=", 0.0),
            (phosphorus, "<", 0.05),
            (oxygen, ">", 12.5),
        ):
            Measurement.objects.create(
                sample=cls.sample, parameter=parameter, operator=operator, value=value
            )

    def setUp(self):
        """Start each test with a valid form and no active filters."""
        self.mixin = DataMixin()
        self.mixin.form = Mock(spec=DataForm)
        self.mixin.form.is_valid.return_value = True
        self.mixin.form.cleaned_data = {
            "date_from": None,
            "date_to": None,
            "waterbody_types": [],
            "projects": [],
        }

    def sample_ids(self, **filters):
        """Return the original IDs in the order produced by the mixin."""
        self.mixin.form.cleaned_data.update(filters)
        return [sample.original_id for sample in self.mixin.get_queryset()]

    def test_default_order(self):
        """Sort newest dates first and break date ties by ascending original ID."""
        self.assertEqual(self.sample_ids(), [5, 6, 2, 3, 4, 1])

    def test_invalid_form_ignores_filters(self):
        """Ignore partial filter values when form validation fails."""
        self.mixin.form.is_valid.return_value = False
        self.assertEqual(self.sample_ids(projects=[self.project]), [5, 6, 2, 3, 4, 1])

    def test_date_from_is_inclusive(self):
        """Keep samples collected on or after the lower date limit."""
        self.assertEqual(self.sample_ids(date_from=date(2025, 5, 1)), [5, 6, 2, 3, 4])

    def test_date_to_is_inclusive(self):
        """Keep samples collected on or before the upper date limit."""
        self.assertEqual(self.sample_ids(date_to=date(2025, 5, 1)), [2, 3, 4, 1])

    def test_waterbody_types(self):
        """Match any selected water body type through the sample's locality."""
        self.assertEqual(
            self.sample_ids(waterbody_types=[self.pond_type]), [5, 3, 4, 1]
        )
        self.assertEqual(
            self.sample_ids(waterbody_types=[self.pond_type, self.pool_type]),
            [5, 6, 2, 3, 4, 1],
        )

    def test_projects(self):
        """Match selected projects and exclude sampling events without a project."""
        self.assertEqual(self.sample_ids(projects=[self.project]), [5, 2, 4, 1])
        self.assertEqual(
            self.sample_ids(projects=[self.project, self.other_project]),
            [5, 2, 3, 4, 1],
        )

    def test_combined_filters(self):
        """Apply both date limits, water body type, and project together."""
        ids = self.sample_ids(
            date_from=date(2025, 5, 1),
            date_to=date(2025, 5, 1),
            waterbody_types=[self.pond_type],
            projects=[self.project],
        )
        self.assertEqual(ids, [4])

    def test_no_matching_samples(self):
        """Return no samples when the selected project has no matching locality."""
        ids = self.sample_ids(
            waterbody_types=[self.pool_type], projects=[self.other_project]
        )
        self.assertEqual(ids, [])

    def test_related_data_is_loaded(self):
        """Build rows from the evaluated queryset without further SQL queries."""
        samples = list(self.mixin.get_queryset())
        columns = dict.fromkeys(["sampling_date", "locality", self.temperature_key])

        with self.assertNumQueries(0):
            rows = self.mixin.get_rows(samples, columns)

        self.assertEqual(len(rows), 6)

    def test_base_row_order(self):
        """Return the five sample fields in the requested column order."""
        columns = dict.fromkeys(
            [
                "sampling_site",
                "locality",
                "reference_code",
                "sampling_date",
                "original_id",
            ]
        )
        self.assertEqual(
            self.mixin.get_row(self.sample, columns),
            ["Přítok", "Horní rybník", "TER-4", date(2025, 5, 1), 4],
        )

    def test_measurement_operators(self):
        """Keep equality numeric and prefix the two inequality values."""
        columns = dict.fromkeys(
            [self.oxygen_key, self.temperature_key, self.phosphorus_key]
        )
        row = self.mixin.get_row(self.sample, columns)

        self.assertEqual(row, ["> 12.5", 0.0, "< 0.05"])
        self.assertIsInstance(row[1], float)

    def test_missing_measurement_and_unknown_column(self):
        """Use empty strings for an absent result and an unknown column."""
        columns = dict.fromkeys([self.temperature_key, "unknown", "original_id"])
        self.assertEqual(self.mixin.get_row(self.unmeasured, columns), ["", "", 2])

    def test_rows_preserve_sample_order(self):
        """Preserve input order and distinguish a measured zero from missing data."""
        columns = dict.fromkeys(["original_id", self.temperature_key])
        rows = self.mixin.get_rows([self.sample, self.unmeasured], columns)
        self.assertEqual(rows, [[4, 0.0], [2, ""]])

    def test_empty_rows(self):
        """Return an empty list when there are no samples."""
        self.assertEqual(self.mixin.get_rows([], {"original_id": "ID"}), [])

    def test_default_formatters(self):
        """Leave dates and numeric values unchanged by default."""
        day = date(2025, 5, 1)
        self.assertEqual(self.mixin.format_date(day), day)
        self.assertEqual(self.mixin.format_number(-2.75), -2.75)

    def test_row_uses_formatters(self):
        """Format dates and values before adding the comparison operator."""
        self.mixin.format_date = lambda day: day.strftime("%d.%m.%Y")
        self.mixin.format_number = lambda value: f"{value:.2f}".replace(".", ",")
        columns = dict.fromkeys(
            [
                "sampling_date",
                self.temperature_key,
                self.phosphorus_key,
                self.oxygen_key,
            ]
        )
        self.assertEqual(
            self.mixin.get_row(self.sample, columns),
            ["01.05.2025", "0,00", "< 0,05", "> 12,50"],
        )
