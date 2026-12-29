import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models
from django.test import SimpleTestCase, TestCase

from .models import BaseModel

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