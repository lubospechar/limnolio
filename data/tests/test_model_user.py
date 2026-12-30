import uuid

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models
from django.test import TestCase

User = get_user_model()


class UserModelTests(TestCase):
    """Check user identifiers and the optional slug."""

    def test_primary_key_is_uuid(self):
        """Verify that a new user has a UUID primary key before the first save."""
        self.assertIsInstance(User._meta.pk, models.UUIDField)
        self.assertIsInstance(User().pk, uuid.UUID)

    def test_slug_accepts_valid_values(self):
        """Accept absent or empty slugs and valid slugs of two to four characters."""
        for slug in (None, "", "LP", "lp1", "L-_2"):
            with self.subTest(slug=slug):
                user = User(username="test.user", slug=slug)
                user.set_unusable_password()
                user.full_clean()

    def test_slug_rejects_invalid_values(self):
        """Distinguish invalid slug characters from length errors."""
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
        """Store NULL for both an omitted slug and an explicitly null slug."""
        first = User.objects.create_user(username="first.user")
        second = User.objects.create_user(username="second.user", slug=None)

        for user in (first, second):
            user.refresh_from_db()
            self.assertIsNone(user.slug)

    def test_duplicate_slug_fails_validation(self):
        """Reject a slug that already belongs to another user."""
        User.objects.create_user(username="first.user", slug="LP")
        user = User(username="second.user", slug="LP")
        user.set_unusable_password()

        with self.assertRaises(ValidationError) as error:
            user.full_clean()
        self.assertEqual(error.exception.error_dict["slug"][0].code, "unique")
