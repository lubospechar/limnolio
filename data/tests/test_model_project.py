import uuid
from datetime import date

from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from ..models import GrantProvider, Project


class ProjectModelTests(TestCase):
    """Check project details and relationships with grant providers."""

    @classmethod
    def setUpTestData(cls):
        """Create two providers and a project funded by the first one."""
        cls.provider = GrantProvider.objects.create(
            abbreviation="TP-1", name="Testovací poskytovatel 1"
        )
        cls.other_provider = GrantProvider.objects.create(
            abbreviation="TP-2", name="Testovací poskytovatel 2"
        )
        cls.project = Project.objects.create(
            abbreviation="NIVY",
            name="Obnova říčních niv",
            grant_provider=cls.provider,
            code="LIM-001",
            start_date=date(2025, 1, 1),
            end_date=date(2027, 12, 31),
        )

    def make_project(self, **overrides):
        """Build an unsaved project with optional field overrides."""
        fields = {
            "abbreviation": "TŮNĚ",
            "name": "Výzkum lesních tůní",
            "grant_provider": self.provider,
            "code": "LIM-002",
            "start_date": date(2024, 2, 29),
            "end_date": date(2026, 6, 30),
        }
        fields.update(overrides)
        return Project(**fields)

    def assert_field_error(self, project, field, code):
        """Require the expected error code on the given project field alone."""
        with self.assertRaises(ValidationError) as error:
            project.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Assign a new project a distinct UUIDv4 before saving."""
        project = self.make_project()
        self.assertIsInstance(Project._meta.pk, models.UUIDField)
        self.assertIsInstance(project.pk, uuid.UUID)
        self.assertEqual(project.pk.version, 4)
        self.assertNotEqual(project.pk, self.project.pk)

    def test_str_returns_name(self):
        """Display the project name as its string representation."""
        self.assertEqual(str(self.project), self.project.name)

    def test_project_round_trip(self):
        """Preserve all project details, including the provider and leap day."""
        project = self.make_project()
        original_pk = project.pk
        project.full_clean()
        project.save()

        saved = Project.objects.get(pk=original_pk)
        self.assertEqual(saved.abbreviation, "TŮNĚ")
        self.assertEqual(saved.name, "Výzkum lesních tůní")
        self.assertEqual(saved.grant_provider, self.provider)
        self.assertEqual(saved.code, "LIM-002")
        self.assertEqual(saved.start_date, date(2024, 2, 29))
        self.assertEqual(saved.end_date, date(2026, 6, 30))

    def test_text_fields_are_required(self):
        """Reject blank and null project abbreviations, names, and codes."""
        for field in ("abbreviation", "name", "code"):
            for value, code in (("", "blank"), (None, "null")):
                with self.subTest(field=field, value=value):
                    project = self.make_project(**{field: value})
                    self.assert_field_error(project, field, code)

    def test_text_length_limits(self):
        """Accept one character and the maximum length, but reject one extra."""
        for field, limit in (("abbreviation", 32), ("name", 255), ("code", 100)):
            for length in (1, limit, limit + 1):
                with self.subTest(field=field, length=length):
                    value = "Ž" * length
                    project = self.make_project(**{field: value})
                    if length > limit:
                        self.assert_field_error(project, field, "max_length")
                    else:
                        project.full_clean()

    def test_project_names_can_repeat(self):
        """Allow two projects to share a name."""
        project = self.make_project(name=self.project.name)
        project.full_clean()
        project.save()
        self.assertEqual(Project.objects.filter(name=self.project.name).count(), 2)

    def test_duplicate_abbreviation_and_code_fail_validation(self):
        """Reject reused abbreviations and codes even across different providers."""
        for field in ("abbreviation", "code"):
            with self.subTest(field=field):
                project = self.make_project(
                    grant_provider=self.other_provider,
                    **{field: getattr(self.project, field)},
                )
                self.assert_field_error(project, field, "unique")

    def test_database_rejects_duplicate_abbreviation_and_code(self):
        """Enforce unique project abbreviations and codes at the database level."""
        for field in ("abbreviation", "code"):
            with self.subTest(field=field):
                project = self.make_project(
                    grant_provider=self.other_provider,
                    **{field: getattr(self.project, field)},
                )
                with self.assertRaises(IntegrityError), transaction.atomic():
                    project.save()

    def test_dates_are_required(self):
        """Reject a missing start date or end date."""
        for field in ("start_date", "end_date"):
            with self.subTest(field=field):
                project = self.make_project(**{field: None})
                self.assert_field_error(project, field, "null")

    def test_invalid_dates_are_rejected(self):
        """Reject February 29 in a non-leap year for either project date."""
        for field in ("start_date", "end_date"):
            with self.subTest(field=field):
                project = self.make_project(**{field: "2025-02-29"})
                self.assert_field_error(project, field, "invalid_date")

    def test_grant_provider_is_required(self):
        """Reject a project with no grant provider."""
        project = self.make_project(grant_provider=None)
        self.assert_field_error(project, "grant_provider", "null")

    def test_unknown_grant_provider_is_rejected(self):
        """Reject a provider UUID that does not identify an existing provider."""
        project = self.make_project()
        project.grant_provider_id = uuid.uuid4()
        self.assert_field_error(project, "grant_provider", "invalid")

    def test_changing_provider_updates_reverse_relations(self):
        """Move the project between the two providers' project lists."""
        project = self.make_project()
        project.save()
        self.assertCountEqual(self.provider.projects.all(), [self.project, project])
        self.assertFalse(self.other_provider.projects.exists())

        project.grant_provider = self.other_provider
        project.full_clean()
        project.save(update_fields=["grant_provider"])

        self.assertCountEqual(self.provider.projects.all(), [self.project])
        self.assertCountEqual(self.other_provider.projects.all(), [project])

    def test_provider_with_projects_cannot_be_deleted(self):
        """Block deletion of a linked provider and preserve both records."""
        with self.assertRaises(ProtectedError) as error:
            self.provider.delete()
        self.assertIn(self.project, error.exception.protected_objects)
        self.assertTrue(GrantProvider.objects.filter(pk=self.provider.pk).exists())
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())

    def test_deleting_project_preserves_provider(self):
        """Keep the provider and remove the deleted project from its project list."""
        self.project.delete()
        self.assertTrue(GrantProvider.objects.filter(pk=self.provider.pk).exists())
        self.assertFalse(self.provider.projects.exists())
