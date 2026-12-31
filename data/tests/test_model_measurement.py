import uuid
from datetime import date

from django.core.exceptions import NON_FIELD_ERRORS, ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from ..models import Locality, Measurement, Parameter, Sample, Sampling, WaterbodyType


class MeasurementModelTests(TestCase):
    """Check measurement values, operators, and the unique sample-parameter pair."""

    @classmethod
    def setUpTestData(cls):
        """Create two samples, two parameters, and one temperature measurement."""
        locality = Locality.objects.create(
            name="Horní rybník",
            waterbody_type=WaterbodyType.objects.create(name="Rybník"),
        )
        sampling = Sampling.objects.create(
            sampling_date=date(2025, 5, 10),
            reference_code="TER/2025/001",
        )
        cls.sample = Sample.objects.create(
            original_id=101, sampling=sampling, locality=locality
        )
        cls.other_sample = Sample.objects.create(
            original_id=102, sampling=sampling, locality=locality
        )
        cls.temperature = Parameter.objects.create(name="Teplota vody", unit="°C")
        cls.ph = Parameter.objects.create(name="pH")
        cls.measurement = Measurement.objects.create(
            sample=cls.sample, parameter=cls.temperature, value=12.5
        )

    def make_measurement(self, **overrides):
        """Build an unsaved measurement for the second sample by default."""
        fields = {
            "sample": self.other_sample,
            "parameter": self.temperature,
            "value": 8.25,
        }
        fields.update(overrides)
        return Measurement(**fields)

    def assert_field_error(self, measurement, field, code):
        """Require the expected validation error on the specified field alone."""
        with self.assertRaises(ValidationError) as error:
            measurement.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Assign a distinct UUIDv4 primary key before the first save."""
        measurement = self.make_measurement()
        self.assertIsInstance(Measurement._meta.pk, models.UUIDField)
        self.assertIsInstance(measurement.pk, uuid.UUID)
        self.assertEqual(measurement.pk.version, 4)
        self.assertNotEqual(measurement.pk, self.measurement.pk)

    def test_str(self):
        """Display the sample, parameter, operator, and value in that order."""
        for parameter in (self.temperature, self.ph):
            for operator in ("=", "<", ">"):
                with self.subTest(parameter=parameter, operator=operator):
                    measurement = self.make_measurement(
                        parameter=parameter, operator=operator
                    )
                    expected = f"{self.other_sample} - {parameter} {operator} 8.25"
                    self.assertEqual(str(measurement), expected)

    def test_default_operator(self):
        """Use equality when no operator is supplied and preserve it on save."""
        measurement = self.make_measurement()
        self.assertEqual(measurement.operator, "=")
        measurement.full_clean()
        measurement.save()
        measurement.refresh_from_db()
        self.assertEqual(measurement.operator, "=")

    def test_valid_operators(self):
        """Accept and store equality, less-than, and greater-than operators."""
        measurement = self.make_measurement()
        for operator in ("=", "<", ">"):
            with self.subTest(operator=operator):
                measurement.operator = operator
                measurement.full_clean()
                measurement.save()
                measurement.refresh_from_db()
                self.assertEqual(measurement.operator, operator)

    def test_invalid_operators(self):
        """Reject missing, empty, and unsupported comparison operators."""
        cases = (
            (None, "null"),
            ("", "blank"),
            ("!", "invalid_choice"),
            ("<=", "invalid_choice"),
            (">=", "invalid_choice"),
        )
        for operator, code in cases:
            with self.subTest(operator=operator):
                measurement = self.make_measurement(operator=operator)
                self.assert_field_error(measurement, "operator", code)

    def test_database_rejects_invalid_operators(self):
        """Reject invalid operators that fit the column even without full_clean()."""
        for operator in ("!", ""):
            with self.subTest(operator=operator):
                measurement = self.make_measurement(operator=operator)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    measurement.save()

    def test_numeric_values(self):
        """Preserve zero, negative values, and positive fractions after saving."""
        measurement = self.make_measurement()
        for value in (0.0, -2.75, 12.625):
            with self.subTest(value=value):
                measurement.value = value
                measurement.full_clean()
                measurement.save()
                measurement.refresh_from_db()
                self.assertEqual(measurement.value, value)

    def test_invalid_values(self):
        """Reject a missing value, an empty string, and nonnumeric text."""
        for value, code in ((None, "null"), ("", "invalid"), ("abc", "invalid")):
            with self.subTest(value=value):
                measurement = self.make_measurement(value=value)
                self.assert_field_error(measurement, "value", code)

    def test_database_rejects_null_value(self):
        """Prevent storage of a measurement with a null numeric value."""
        measurement = self.make_measurement(value=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            measurement.save()

    def test_required_relations(self):
        """Require both a sample and a parameter during model validation."""
        for field in ("sample", "parameter"):
            with self.subTest(field=field):
                measurement = self.make_measurement(**{field: None})
                self.assert_field_error(measurement, field, "null")

    def test_unknown_relations(self):
        """Reject UUIDs that do not identify an existing sample or parameter."""
        for field in ("sample", "parameter"):
            with self.subTest(field=field):
                measurement = self.make_measurement()
                setattr(measurement, f"{field}_id", uuid.uuid4())
                self.assert_field_error(measurement, field, "invalid")

    def test_duplicate_pair_fails_validation(self):
        """Reject a repeated pair even when both operator and value differ."""
        duplicate = self.make_measurement(sample=self.sample, operator="<")
        with self.assertRaises(ValidationError) as error:
            duplicate.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {NON_FIELD_ERRORS})
        self.assertEqual(errors[NON_FIELD_ERRORS][0].code, "unique_together")

    def test_database_rejects_duplicate_pair(self):
        """Enforce one result per sample and parameter without full_clean()."""
        duplicate = self.make_measurement(sample=self.sample, operator=">")
        with self.assertRaises(IntegrityError), transaction.atomic():
            duplicate.save()

    def test_multiple_parameters_per_sample(self):
        """Allow one sample to have separate temperature and pH results."""
        ph_result = self.make_measurement(sample=self.sample, parameter=self.ph)
        ph_result.full_clean()
        ph_result.save()

        self.assertCountEqual(
            self.sample.measurements.all(), [self.measurement, ph_result]
        )
        self.assertCountEqual(self.ph.measurements.all(), [ph_result])

    def test_same_parameter_for_multiple_samples(self):
        """Allow the same parameter to be measured in two different samples."""
        measurement = self.make_measurement()
        measurement.full_clean()
        measurement.save()

        self.assertCountEqual(
            self.temperature.measurements.all(), [self.measurement, measurement]
        )
        self.assertCountEqual(self.other_sample.measurements.all(), [measurement])

    def test_update_existing_result(self):
        """Change the result without changing its UUID or creating another row."""
        original_pk = self.measurement.pk
        self.measurement.operator = "<"
        self.measurement.value = 0.25
        self.measurement.full_clean()
        self.measurement.save()

        saved = self.sample.measurements.get(parameter=self.temperature)
        self.assertEqual(saved.pk, original_pk)
        self.assertEqual(saved.operator, "<")
        self.assertEqual(saved.value, 0.25)

    def test_sample_is_protected(self):
        """Block deletion of a sample that still has a measurement."""
        with self.assertRaises(ProtectedError) as error:
            self.sample.delete()
        self.assertIn(self.measurement, error.exception.protected_objects)

    def test_parameter_is_protected(self):
        """Block deletion of a parameter that still has a measurement."""
        with self.assertRaises(ProtectedError) as error:
            self.temperature.delete()
        self.assertIn(self.measurement, error.exception.protected_objects)

    def test_deleting_measurement_preserves_parents(self):
        """Keep both the sample and parameter after deleting their result."""
        self.measurement.delete()
        self.sample.refresh_from_db()
        self.temperature.refresh_from_db()
        self.assertFalse(self.sample.measurements.exists())
        self.assertFalse(self.temperature.measurements.exists())
