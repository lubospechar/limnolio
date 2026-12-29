import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models, IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from .models import BaseModel, GrantProvider

User = get_user_model()

# Verify that BaseModel is abstract and defines a non-editable UUID
# primary key with uuid.uuid4 as its default generator.
class BaseModelTests(SimpleTestCase):
    def test_is_abstract(self):
        self.assertTrue(BaseModel._meta.abstract)

    def test_primary_key(self):
        field = BaseModel._meta.get_field("id")

        self.assertIsInstance(field, models.UUIDField)
        self.assertTrue(field.primary_key)
        self.assertIs(field.default, uuid.uuid4)
        self.assertFalse(field.editable)

# Verify that new users receive a UUID before saving. Check which slug
# values pass validation, the error codes for invalid values, and whether
# multiple users can be saved without a slug.
class UserModelTests(TestCase):
    def test_primary_key_is_uuid(self):
        self.assertIsInstance(User._meta.pk, models.UUIDField)
        self.assertIsInstance(User().pk, uuid.UUID)

    def test_slug_accepts_valid_values(self):
        for slug in (None, "", "LP", "lp1", "L-_2"):
            with self.subTest(slug=slug):
                user = User(username="test.user", slug=slug)
                user.set_unusable_password()
                user.full_clean()

    def test_slug_rejects_invalid_values(self):
        cases = (
            ("L", "min_length"),
            ("ABCDE", "max_length"),
            ("L P", "invalid"),
            ("L.P", "invalid"),
            ("ČP", "invalid"),
        )
        for slug, code in cases:
            with self.subTest(slug=slug):
                user = User(username="test.user", slug=slug)
                user.set_unusable_password()
                with self.assertRaises(ValidationError) as error:
                    user.full_clean()
                self.assertEqual(error.exception.error_dict["slug"][0].code, code)

    def test_multiple_users_can_omit_slug(self):
        first = User.objects.create_user(username="first.user")
        second = User.objects.create_user(username="second.user", slug=None)

        for user in (first, second):
            user.refresh_from_db()
            self.assertIsNone(user.slug)

    def test_duplicate_slug_fails_validation(self):
        User.objects.create_user(username="first.user", slug="LP")

# Test GrantProvider UUID generation, string representation, required fields,
# length constraints, and uniqueness at both model and database levels.
# Verify that renaming a provider preserves its UUID and abbreviation.
class GrantProviderModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.provider = GrantProvider.objects.create(
            abbreviation="TP-1",
            name="Testovací poskytovatel 1",
        )

    def assert_field_error(self, provider, field, code):
        with self.assertRaises(ValidationError) as error:
            provider.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        provider = GrantProvider()
        self.assertIsInstance(GrantProvider._meta.pk, models.UUIDField)
        self.assertIsInstance(provider.pk, uuid.UUID)
        self.assertEqual(provider.pk.version, 4)

    def test_str_returns_abbreviation(self):
        self.assertEqual(str(self.provider), self.provider.abbreviation)

    def test_valid_lengths(self):
        for abbreviation, name in (("A", "B"), ("Č" * 32, "Ž" * 255)):
            with self.subTest(lengths=(len(abbreviation), len(name))):
                provider = GrantProvider(abbreviation=abbreviation, name=name)
                provider.full_clean()
                provider.save()
                provider.refresh_from_db()
                self.assertEqual(provider.abbreviation, abbreviation)
                self.assertEqual(provider.name, name)

    def test_invalid_abbreviation(self):
        for value, code in (("", "blank"), (None, "null"), ("A" * 33, "max_length")):
            with self.subTest(value=value):
                provider = GrantProvider(abbreviation=value, name="Jiný poskytovatel")
                self.assert_field_error(provider, "abbreviation", code)

    def test_invalid_name(self):
        for value, code in (("", "blank"), (None, "null"), ("A" * 256, "max_length")):
            with self.subTest(value=value):
                provider = GrantProvider(abbreviation="TP-2", name=value)
                self.assert_field_error(provider, "name", code)

    def test_duplicate_abbreviation_fails_validation(self):
        provider = GrantProvider(
            abbreviation=self.provider.abbreviation,
            name="Jiný poskytovatel",
        )
        self.assert_field_error(provider, "abbreviation", "unique")

    def test_duplicate_name_fails_validation(self):
        provider = GrantProvider(abbreviation="TP-2", name=self.provider.name)
        self.assert_field_error(provider, "name", "unique")

    def test_database_rejects_duplicate_abbreviation(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            GrantProvider.objects.create(
                abbreviation=self.provider.abbreviation,
                name="Jiný poskytovatel",
            )

    def test_database_rejects_duplicate_name(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            GrantProvider.objects.create(abbreviation="TP-2", name=self.provider.name)

    def test_provider_can_be_renamed(self):
        original_pk = self.provider.pk
        original_abbreviation = self.provider.abbreviation
        self.provider.name = "Nový název poskytovatele"
        self.provider.full_clean()
        self.provider.save()

        updated = GrantProvider.objects.get(pk=original_pk)
        self.assertEqual(updated.name, "Nový název poskytovatele")
        self.assertEqual(updated.abbreviation, original_abbreviation)
