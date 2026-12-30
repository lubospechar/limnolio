import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.test import TestCase

from ..models import WaterbodyType


class WaterbodyTypeModelTests(TestCase):
    """Check water body type names and identifiers."""

    @classmethod
    def setUpTestData(cls):
        """Create a water body type for uniqueness checks and updates."""
        cls.waterbody_type = WaterbodyType.objects.create(name="Rybník")

    def assert_name_error(self, name, code):
        """Require the expected validation error on the name field alone."""
        with self.assertRaises(ValidationError) as error:
            WaterbodyType(name=name).full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {"name"})
        self.assertIn(code, [item.code for item in errors["name"]])

    def test_primary_key_is_uuid(self):
        """Assign a new water body type a distinct UUIDv4 before saving."""
        waterbody_type = WaterbodyType(name="Tůň")
        self.assertIsInstance(WaterbodyType._meta.pk, models.UUIDField)
        self.assertIsInstance(waterbody_type.pk, uuid.UUID)
        self.assertEqual(waterbody_type.pk.version, 4)
        self.assertNotEqual(waterbody_type.pk, self.waterbody_type.pk)

    def test_str_returns_name(self):
        """Display the water body type's name as its string representation."""
        self.assertEqual(str(self.waterbody_type), self.waterbody_type.name)

    def test_name_is_required(self):
        """Reject blank and null water body type names."""
        for value, code in (("", "blank"), (None, "null")):
            with self.subTest(value=value):
                self.assert_name_error(value, code)

    def test_valid_name_lengths(self):
        """Preserve Unicode names of 1 and 100 characters after saving."""
        for length in (1, 100):
            with self.subTest(length=length):
                name = "Ř" * length
                waterbody_type = WaterbodyType(name=name)
                waterbody_type.full_clean()
                waterbody_type.save()
                waterbody_type.refresh_from_db()
                self.assertEqual(waterbody_type.name, name)

    def test_name_over_100_characters_is_rejected(self):
        """Reject a water body type name with 101 characters."""
        self.assert_name_error("A" * 101, "max_length")

    def test_duplicate_name_fails_validation(self):
        """Report a uniqueness error when a water body type name is reused."""
        self.assert_name_error(self.waterbody_type.name, "unique")

    def test_database_rejects_duplicate_name(self):
        """Enforce unique type names in the database without model validation."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            WaterbodyType.objects.create(name=self.waterbody_type.name)

    def test_renaming_preserves_uuid(self):
        """Keep the original UUID and display the new name after renaming a type."""
        original_pk = self.waterbody_type.pk
        self.waterbody_type.name = "Průtočný rybník"
        self.waterbody_type.full_clean()
        self.waterbody_type.save()

        saved = WaterbodyType.objects.get(pk=original_pk)
        self.assertEqual(saved.name, "Průtočný rybník")
        self.assertEqual(str(saved), saved.name)
