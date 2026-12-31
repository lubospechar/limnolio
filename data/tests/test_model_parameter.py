import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.test import TestCase

from ..models import Parameter


class ParameterModelTests(TestCase):
    """Check parameter names, optional descriptions, units, and display labels."""

    @classmethod
    def setUpTestData(cls):
        """Create a parameter with a description and a unit for reuse in tests."""
        cls.parameter = Parameter.objects.create(
            name="Teplota vody",
            description="Teplota vody v místě odběru.",
            unit="°C",
        )

    def assert_field_error(self, parameter, field, code):
        """Require the expected validation error on the specified field alone."""
        with self.assertRaises(ValidationError) as error:
            parameter.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Assign a distinct UUIDv4 primary key before the first save."""
        parameter = Parameter(name="pH")
        self.assertIsInstance(Parameter._meta.pk, models.UUIDField)
        self.assertIsInstance(parameter.pk, uuid.UUID)
        self.assertEqual(parameter.pk.version, 4)
        self.assertNotEqual(parameter.pk, self.parameter.pk)

    def test_str_with_unit(self):
        """Display the unit in square brackets after the parameter name."""
        self.assertEqual(str(self.parameter), "Teplota vody [°C]")

    def test_str_without_unit(self):
        """Display only the name when the unit is empty."""
        parameter = Parameter(name="pH", unit="")
        self.assertEqual(str(parameter), "pH")

    def test_name_is_required(self):
        """Reject both blank and null parameter names."""
        for value, code in (("", "blank"), (None, "null")):
            with self.subTest(value=value):
                self.assert_field_error(Parameter(name=value), "name", code)

    def test_name_length_limits(self):
        """Store names of 1 and 100 characters and reject a 101-character name."""
        for length in (1, 100):
            with self.subTest(length=length):
                name = "Ž" * length
                parameter = Parameter(name=name)
                parameter.full_clean()
                parameter.save()
                parameter.refresh_from_db()
                self.assertEqual(parameter.name, name)

        self.assert_field_error(Parameter(name="Ž" * 101), "name", "max_length")

    def test_duplicate_name_fails_validation(self):
        """Reject an existing parameter name even when the unit differs."""
        parameter = Parameter(name=self.parameter.name, unit="K")
        self.assert_field_error(parameter, "name", "unique")

    def test_database_rejects_duplicate_name(self):
        """Enforce unique names in the database even without model validation."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            Parameter.objects.create(name=self.parameter.name, unit="K")

    def test_optional_fields(self):
        """Allow a name alone and store both omitted fields as empty strings."""
        parameter = Parameter(name="pH")
        parameter.full_clean()
        parameter.save()
        parameter.refresh_from_db()

        self.assertEqual(parameter.description, "")
        self.assertEqual(parameter.unit, "")

    def test_unit_length_limits(self):
        """Store units of 1 and 32 characters and reject a 33-character unit."""
        for length in (1, 32):
            with self.subTest(length=length):
                unit = "µ" * length
                parameter = Parameter(name=f"Veličina {length}", unit=unit)
                parameter.full_clean()
                parameter.save()
                parameter.refresh_from_db()
                self.assertEqual(parameter.unit, unit)

        parameter = Parameter(name="Veličina 33", unit="µ" * 33)
        self.assert_field_error(parameter, "unit", "max_length")

    def test_shared_unit(self):
        """Allow different parameters to use the same unit of measurement."""
        parameter = Parameter(name="Teplota vzduchu", unit=self.parameter.unit)
        parameter.full_clean()
        parameter.save()

        matches = Parameter.objects.filter(unit=self.parameter.unit)
        self.assertCountEqual(matches, [self.parameter, parameter])

    def test_unicode_round_trip(self):
        """Preserve diacritics, line breaks, and unit symbols after saving."""
        description = "Měření přímo při odběru.\nPřepočet na teplotu 25 °C."
        parameter = Parameter(name="Vodivost", description=description, unit="µS/cm")
        parameter.full_clean()
        parameter.save()
        parameter.refresh_from_db()

        self.assertEqual(parameter.description, description)
        self.assertEqual(parameter.unit, "µS/cm")
        self.assertEqual(str(parameter), "Vodivost [µS/cm]")

    def test_clear_optional_fields(self):
        """Clear both optional fields and remove the unit from the display label."""
        self.parameter.description = ""
        self.parameter.unit = ""
        self.parameter.full_clean()
        self.parameter.save(update_fields=["description", "unit"])
        self.parameter.refresh_from_db()

        self.assertEqual(self.parameter.description, "")
        self.assertEqual(self.parameter.unit, "")
        self.assertEqual(str(self.parameter), "Teplota vody")

    def test_database_rejects_null_values(self):
        """Reject SQL NULL in the description and unit columns."""
        for field in ("description", "unit"):
            with self.subTest(field=field):
                parameter = Parameter(name="Kyslík", **{field: None})
                with self.assertRaises(IntegrityError), transaction.atomic():
                    parameter.save()
