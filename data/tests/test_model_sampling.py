import uuid
from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from ..models import GrantProvider, Project, Sampling


class SamplingModelTests(TestCase):
    """Check sampling records, reference codes, dates, notes, and project links."""

    @classmethod
    def setUpTestData(cls):
        """Create two projects and a sampling event linked to the first one."""
        provider = GrantProvider.objects.create(
            abbreviation="TP-1", name="Testovací poskytovatel"
        )
        cls.project = Project.objects.create(
            abbreviation="NIVY",
            name="Obnova říčních niv",
            grant_provider=provider,
            code="LIM-001",
            start_date=date(2024, 1, 1),
            end_date=date(2026, 12, 31),
        )
        cls.other_project = Project.objects.create(
            abbreviation="TŮNĚ",
            name="Výzkum lesních tůní",
            grant_provider=provider,
            code="LIM-002",
            start_date=date(2024, 1, 1),
            end_date=date(2026, 12, 31),
        )
        cls.sampling = Sampling.objects.create(
            project=cls.project,
            sampling_date=date(2024, 2, 15),
            reference_code="TER/2024/001",
        )

    def make_sampling(self, **overrides):
        """Build an unsaved sampling record with optional field overrides."""
        fields = {
            "project": self.project,
            "sampling_date": date(2024, 2, 29),
            "reference_code": "TER/2024/002",
        }
        fields.update(overrides)
        return Sampling(**fields)

    def assert_field_error(self, sampling, field, code):
        """Require the expected error code on the given sampling field alone."""
        with self.assertRaises(ValidationError) as error:
            sampling.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Assign a new sampling record a distinct UUIDv4 before saving."""
        sampling = self.make_sampling()
        self.assertIsInstance(Sampling._meta.pk, models.UUIDField)
        self.assertIsInstance(sampling.pk, uuid.UUID)
        self.assertEqual(sampling.pk.version, 4)
        self.assertNotEqual(sampling.pk, self.sampling.pk)

    def test_str_returns_reference_code(self):
        """Display the sampling reference code as the string representation."""
        self.assertEqual(str(self.sampling), self.sampling.reference_code)

    def test_sampling_round_trip(self):
        """Preserve the project, leap day, reference code, and multiline notes."""
        notes = "Odběr u levého břehu.\nPo dešti zvýšený průtok."
        sampling = self.make_sampling(notes=notes)
        original_pk = sampling.pk
        sampling.full_clean()
        sampling.save()

        saved = Sampling.objects.get(pk=original_pk)
        self.assertEqual(saved.project, self.project)
        self.assertEqual(saved.sampling_date, date(2024, 2, 29))
        self.assertEqual(saved.reference_code, "TER/2024/002")
        self.assertEqual(saved.notes, notes)

    def test_reference_code_is_required(self):
        """Reject both blank and null reference codes."""
        for value, code in (("", "blank"), (None, "null")):
            with self.subTest(value=value):
                sampling = self.make_sampling(reference_code=value)
                self.assert_field_error(sampling, "reference_code", code)

    def test_reference_code_length_limits(self):
        """Store codes of 1 and 32 characters and reject a 33-character code."""
        for length in (1, 32):
            with self.subTest(length=length):
                sampling = self.make_sampling(reference_code="R" * length)
                sampling.full_clean()
                sampling.save()
                sampling.refresh_from_db()
                self.assertEqual(sampling.reference_code, "R" * length)

        sampling = self.make_sampling(reference_code="R" * 33)
        self.assert_field_error(sampling, "reference_code", "max_length")

    def test_duplicate_reference_code_fails_validation(self):
        """Reject a reused code on another project or on an unassigned sampling."""
        for project in (self.other_project, None):
            with self.subTest(project=project):
                sampling = self.make_sampling(
                    project=project,
                    reference_code=self.sampling.reference_code,
                )
                self.assert_field_error(sampling, "reference_code", "unique")

    def test_database_rejects_duplicate_reference_code(self):
        """Enforce unique codes in the database regardless of project assignment."""
        for project in (self.other_project, None):
            with self.subTest(project=project):
                sampling = self.make_sampling(
                    project=project,
                    reference_code=self.sampling.reference_code,
                )
                with self.assertRaises(IntegrityError), transaction.atomic():
                    sampling.save()

    def test_sampling_date_is_required(self):
        """Reject a missing sampling date."""
        sampling = self.make_sampling(sampling_date=None)
        self.assert_field_error(sampling, "sampling_date", "null")

    def test_invalid_sampling_date_is_rejected(self):
        """Reject February 29 as a sampling date in a non-leap year."""
        sampling = self.make_sampling(sampling_date="2025-02-29")
        self.assert_field_error(sampling, "sampling_date", "invalid_date")

    def test_sampling_can_be_saved_without_project(self):
        """Save a sampling event with no project and reload the empty link."""
        sampling = Sampling(
            sampling_date=date(2024, 2, 29),
            reference_code="TER/2024/002",
        )
        sampling.full_clean()
        sampling.save()
        sampling.refresh_from_db()

        self.assertIsNone(sampling.project_id)
        self.assertIsNone(sampling.project)

    def test_project_is_optional_in_forms(self):
        """Allow a blank project selection and convert it to None."""
        field = Sampling._meta.get_field("project").formfield()
        self.assertFalse(field.required)
        self.assertIsNone(field.clean(""))

    def test_project_can_be_assigned_later(self):
        """Link an unassigned sampling to a project and check the reverse lookup."""
        sampling = self.make_sampling(project=None)
        sampling.full_clean()
        sampling.save()
        sampling.refresh_from_db()
        self.assertIsNone(sampling.project_id)

        sampling.project = self.other_project
        sampling.full_clean()
        sampling.save(update_fields=["project"])
        sampling.refresh_from_db()

        self.assertEqual(sampling.project, self.other_project)
        self.assertCountEqual(self.other_project.samplings.all(), [sampling])

    def test_project_can_be_unlinked(self):
        """Remove the project link while preserving the sampling and the project."""
        sampling = self.sampling
        original_pk = sampling.pk
        sampling.project = None
        sampling.full_clean()
        sampling.save(update_fields=["project"])

        saved = Sampling.objects.get(pk=original_pk)
        self.assertIsNone(saved.project_id)
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        self.assertFalse(self.project.samplings.exists())

    def test_unknown_project_is_rejected(self):
        """Reject a project UUID that does not identify an existing project."""
        sampling = self.make_sampling()
        sampling.project_id = uuid.uuid4()
        self.assert_field_error(sampling, "project", "invalid")

    def test_multiple_samplings_per_project_on_same_day(self):
        """Allow multiple sampling events for one project on the same day."""
        sampling = self.make_sampling(sampling_date=self.sampling.sampling_date)
        sampling.full_clean()
        sampling.save()

        same_day = self.project.samplings.filter(sampling_date=sampling.sampling_date)
        self.assertCountEqual(same_day, [self.sampling, sampling])

    def test_notes_are_optional(self):
        """Allow notes to be omitted on creation and cleared after an update."""
        sampling = self.make_sampling()
        sampling.full_clean()
        sampling.save()
        sampling.refresh_from_db()
        self.assertEqual(sampling.notes, "")

        sampling.notes = "Poznámka k odběru"
        sampling.save(update_fields=["notes"])
        sampling.notes = ""
        sampling.full_clean()
        sampling.save(update_fields=["notes"])
        sampling.refresh_from_db()
        self.assertEqual(sampling.notes, "")

    def test_database_rejects_null_notes(self):
        """Reject SQL NULL in the notes column when saving directly."""
        sampling = self.make_sampling(notes=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            sampling.save()

    def test_changing_project_updates_reverse_relations(self):
        """Move a sampling between projects and check both reverse lookups."""
        sampling = self.make_sampling()
        sampling.save()
        self.assertCountEqual(self.project.samplings.all(), [self.sampling, sampling])
        self.assertFalse(self.other_project.samplings.exists())

        sampling.project = self.other_project
        sampling.full_clean()
        sampling.save(update_fields=["project"])

        self.assertCountEqual(self.project.samplings.all(), [self.sampling])
        self.assertCountEqual(self.other_project.samplings.all(), [sampling])

    def test_project_with_samplings_cannot_be_deleted(self):
        """Protect a project from deletion while a sampling still refers to it."""
        with self.assertRaises(ProtectedError) as error:
            self.project.delete()
        self.assertIn(self.sampling, error.exception.protected_objects)
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        self.assertTrue(Sampling.objects.filter(pk=self.sampling.pk).exists())

    def test_deleting_sampling_preserves_project(self):
        """Keep the project when its last sampling record is deleted."""
        self.sampling.delete()
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        self.assertFalse(self.project.samplings.exists())
