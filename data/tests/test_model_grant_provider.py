import uuid

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.test import TestCase

from ..models import GrantProvider


class GrantProviderModelTests(TestCase):
    """Check grant provider names, abbreviations, and identifiers."""

    @classmethod
    def setUpTestData(cls):
        """Create a provider for uniqueness checks and updates."""
        cls.provider = GrantProvider.objects.create(
            abbreviation="TP-1",
            name="Testovací poskytovatel 1",
        )

    def assert_field_error(self, provider, field, code):
        """Require the expected error code on the given provider field alone."""
        with self.assertRaises(ValidationError) as error:
            provider.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Verify that a new provider receives a UUIDv4 before saving."""
        provider = GrantProvider()
        self.assertIsInstance(GrantProvider._meta.pk, models.UUIDField)
        self.assertIsInstance(provider.pk, uuid.UUID)
        self.assertEqual(provider.pk.version, 4)

    def test_str_returns_abbreviation(self):
        """Display the provider's abbreviation as its string representation."""
        self.assertEqual(str(self.provider), self.provider.abbreviation)

    def test_valid_lengths(self):
        """Preserve both single characters and maximum-length Unicode values."""
        for abbreviation, name in (("A", "B"), ("Č" * 32, "Ž" * 255)):
            with self.subTest(lengths=(len(abbreviation), len(name))):
                provider = GrantProvider(abbreviation=abbreviation, name=name)
                provider.full_clean()
                provider.save()
                provider.refresh_from_db()
                self.assertEqual(provider.abbreviation, abbreviation)
                self.assertEqual(provider.name, name)

    def test_invalid_abbreviation(self):
        """Reject blank and null abbreviations and those longer than 32 characters."""
        for value, code in (("", "blank"), (None, "null"), ("A" * 33, "max_length")):
            with self.subTest(value=value):
                provider = GrantProvider(abbreviation=value, name="Jiný poskytovatel")
                self.assert_field_error(provider, "abbreviation", code)

    def test_invalid_name(self):
        """Reject blank and null names and those longer than 255 characters."""
        for value, code in (("", "blank"), (None, "null"), ("A" * 256, "max_length")):
            with self.subTest(value=value):
                provider = GrantProvider(abbreviation="TP-2", name=value)
                self.assert_field_error(provider, "name", code)

    def test_duplicate_abbreviation_fails_validation(self):
        """Reject a reused abbreviation even when the provider name differs."""
        provider = GrantProvider(
            abbreviation=self.provider.abbreviation,
            name="Jiný poskytovatel",
        )
        self.assert_field_error(provider, "abbreviation", "unique")

    def test_duplicate_name_fails_validation(self):
        """Reject a reused provider name even when the abbreviation differs."""
        provider = GrantProvider(abbreviation="TP-2", name=self.provider.name)
        self.assert_field_error(provider, "name", "unique")

    def test_database_rejects_duplicate_abbreviation(self):
        """Enforce unique abbreviations in the database without model validation."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            GrantProvider.objects.create(
                abbreviation=self.provider.abbreviation,
                name="Jiný poskytovatel",
            )

    def test_database_rejects_duplicate_name(self):
        """Enforce unique provider names in the database without model validation."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            GrantProvider.objects.create(abbreviation="TP-2", name=self.provider.name)

    def test_provider_can_be_renamed(self):
        """Preserve the provider's UUID and abbreviation when its name changes."""
        original_pk = self.provider.pk
        original_abbreviation = self.provider.abbreviation
        self.provider.name = "Nový název poskytovatele"
        self.provider.full_clean()
        self.provider.save()

        updated = GrantProvider.objects.get(pk=original_pk)
        self.assertEqual(updated.name, "Nový název poskytovatele")
        self.assertEqual(updated.abbreviation, original_abbreviation)
