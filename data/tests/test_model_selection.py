import uuid
from datetime import date, timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.test import TestCase
from django.utils import timezone

from ..models import Selection, User


class SelectionModelTests(TestCase):
    """Check saved form data, ownership, display names, and creation time."""

    @classmethod
    def setUpTestData(cls):
        """Create two users and a named selection belonging to the first user."""
        cls.user = User.objects.create_user(username="jana.novakova")
        cls.other_user = User.objects.create_user(username="petr.novak")
        cls.data = {
            "date_from": "2025-05-01",
            "date_to": "2025-05-31",
            "columns": ["sampling_date", "locality"],
            "projects": [str(uuid.uuid4())],
            f"parameter_{uuid.uuid4()}": True,
        }
        cls.selection = Selection.objects.create(
            user=cls.user, data=cls.data, name="Květnové odběry"
        )

    def assert_field_error(self, selection, field, code):
        """Require the expected validation error on the specified field alone."""
        with self.assertRaises(ValidationError) as error:
            selection.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Assign a distinct UUIDv4 primary key before the first save."""
        selection = Selection(user=self.user, data=self.data)

        self.assertIsInstance(Selection._meta.pk, models.UUIDField)
        self.assertIsInstance(selection.pk, uuid.UUID)
        self.assertEqual(selection.pk.version, 4)
        self.assertNotEqual(selection.pk, self.selection.pk)

    def test_str_with_name(self):
        """Display the selection name when one is provided."""
        self.assertEqual(str(self.selection), "Květnové odběry")

    def test_str_without_name(self):
        """Allow an omitted name and display the selection UUID instead."""
        selection = Selection(user=self.user, data=self.data)
        selection.full_clean()
        selection.save()
        selection.refresh_from_db()

        self.assertEqual(selection.name, "")
        self.assertEqual(str(selection), str(selection.pk))

    def test_name_length_limits(self):
        """Accept a 100-character name and reject a 101-character name."""
        self.selection.name = "Ž" * 100
        self.selection.full_clean()
        self.selection.save()
        self.selection.refresh_from_db()
        self.assertEqual(self.selection.name, "Ž" * 100)

        self.selection.name = "Ž" * 101
        self.assert_field_error(self.selection, "name", "max_length")

    def test_saved_form_data(self):
        """Preserve date strings, ordered columns, UUID strings, and checkboxes."""
        selection = Selection.objects.get(pk=self.selection.pk)

        self.assertEqual(selection.user, self.user)
        self.assertEqual(selection.data, self.data)

    def test_data_is_required(self):
        """Reject missing or empty JSON data during model validation."""
        for value, code in ((None, "null"), ({}, "blank"), ([], "blank")):
            with self.subTest(data=value):
                selection = Selection(user=self.user, data=value)
                self.assert_field_error(selection, "data", code)

    def test_non_serializable_data(self):
        """Reject Python date and UUID objects that the JSON encoder cannot store."""
        for data in (
            {"date_from": date(2025, 5, 1)},
            {"projects": [uuid.uuid4()]},
        ):
            with self.subTest(data=data):
                selection = Selection(user=self.user, data=data)
                self.assert_field_error(selection, "data", "invalid")

    def test_user_is_required(self):
        """Require an owner when validating a selection."""
        selection = Selection(data=self.data)
        self.assert_field_error(selection, "user", "null")

    def test_unknown_user(self):
        """Reject a user UUID that does not belong to an existing account."""
        selection = Selection(user_id=uuid.uuid4(), data=self.data)
        self.assert_field_error(selection, "user", "invalid")

    def test_database_rejects_null_fields(self):
        """Enforce non-null user, data, and name columns without full_clean()."""
        for field in ("user", "data", "name"):
            with self.subTest(field=field):
                selection = Selection(user=self.user, data=self.data)
                setattr(selection, field, None)
                with self.assertRaises(IntegrityError), transaction.atomic():
                    selection.save()

    def test_created_at(self):
        """Set the creation time on the first save and preserve it on updates."""
        selection = Selection(user=self.user, data=self.data)
        self.assertIsNone(selection.created_at)

        created_at = timezone.now() - timedelta(days=1)
        with patch.object(timezone, "now", return_value=created_at):
            selection.save()
        selection.refresh_from_db()
        self.assertEqual(selection.created_at, created_at)

        selection.name = "Nový název"
        selection.data = {"columns": ["original_id"]}
        selection.save()
        selection.refresh_from_db()
        self.assertEqual(selection.created_at, created_at)
        self.assertEqual(selection.name, "Nový název")
        self.assertEqual(selection.data, {"columns": ["original_id"]})

    def test_user_selections(self):
        """Allow repeated names and return only the selected user's records."""
        second = Selection.objects.create(
            user=self.user, data={"columns": ["locality"]}, name=self.selection.name
        )
        other = Selection.objects.create(
            user=self.other_user, data=self.data, name=self.selection.name
        )

        self.assertCountEqual(self.user.selections.all(), [self.selection, second])
        self.assertEqual(list(self.other_user.selections.all()), [other])

    def test_delete_user(self):
        """Delete the owner's selections and keep those belonging to other users."""
        second = Selection.objects.create(user=self.user, data=self.data)
        other = Selection.objects.create(user=self.other_user, data=self.data)
        owned_ids = [self.selection.pk, second.pk]

        self.user.delete()

        self.assertFalse(Selection.objects.filter(pk__in=owned_ids).exists())
        self.assertTrue(Selection.objects.filter(pk=other.pk).exists())

    def test_delete_selection(self):
        """Keep the user account when a saved selection is deleted."""
        self.selection.delete()

        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())
