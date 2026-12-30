import uuid
from datetime import date

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import models, IntegrityError, transaction
from django.forms import modelform_factory
from django.test import SimpleTestCase, TestCase
from django.db.models.deletion import ProtectedError

from .models import BaseModel, GrantProvider, Project, Sampling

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

# Test the Project model's UUID, text representation, field validation, and relationships.
# Verify that abbreviations and codes are unique, names may repeat, and funding
# providers cannot be deleted while projects refer to them.
class ProjectModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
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
        with self.assertRaises(ValidationError) as error:
            project.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        project = self.make_project()
        self.assertIsInstance(Project._meta.pk, models.UUIDField)
        self.assertIsInstance(project.pk, uuid.UUID)
        self.assertEqual(project.pk.version, 4)
        self.assertNotEqual(project.pk, self.project.pk)

    def test_str_returns_name(self):
        self.assertEqual(str(self.project), self.project.name)

    def test_project_round_trip(self):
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
        for field in ("abbreviation", "name", "code"):
            for value, code in (("", "blank"), (None, "null")):
                with self.subTest(field=field, value=value):
                    project = self.make_project(**{field: value})
                    self.assert_field_error(project, field, code)

    def test_text_length_limits(self):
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
        project = self.make_project(name=self.project.name)
        project.full_clean()
        project.save()
        self.assertEqual(Project.objects.filter(name=self.project.name).count(), 2)

    def test_duplicate_abbreviation_and_code_fail_validation(self):
        for field in ("abbreviation", "code"):
            with self.subTest(field=field):
                project = self.make_project(
                    grant_provider=self.other_provider,
                    **{field: getattr(self.project, field)},
                )
                self.assert_field_error(project, field, "unique")

    def test_database_rejects_duplicate_abbreviation_and_code(self):
        for field in ("abbreviation", "code"):
            with self.subTest(field=field):
                project = self.make_project(
                    grant_provider=self.other_provider,
                    **{field: getattr(self.project, field)},
                )
                with self.assertRaises(IntegrityError), transaction.atomic():
                    project.save()

    def test_dates_are_required(self):
        for field in ("start_date", "end_date"):
            with self.subTest(field=field):
                project = self.make_project(**{field: None})
                self.assert_field_error(project, field, "null")

    def test_invalid_dates_are_rejected(self):
        for field in ("start_date", "end_date"):
            with self.subTest(field=field):
                project = self.make_project(**{field: "2025-02-29"})
                self.assert_field_error(project, field, "invalid_date")

    def test_grant_provider_is_required(self):
        project = self.make_project(grant_provider=None)
        self.assert_field_error(project, "grant_provider", "null")

    def test_unknown_grant_provider_is_rejected(self):
        project = self.make_project()
        project.grant_provider_id = uuid.uuid4()
        self.assert_field_error(project, "grant_provider", "invalid")

    def test_changing_provider_updates_reverse_relations(self):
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
        with self.assertRaises(ProtectedError) as error:
            self.provider.delete()
        self.assertIn(self.project, error.exception.protected_objects)
        self.assertTrue(GrantProvider.objects.filter(pk=self.provider.pk).exists())
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())

    def test_deleting_project_preserves_provider(self):
        self.project.delete()
        self.assertTrue(GrantProvider.objects.filter(pk=self.provider.pk).exists())
        self.assertFalse(self.provider.projects.exists())

# Test the Sampling model's UUID, text representation, date, and optional notes.
# Reference codes must be unique even when several samplings occur on the same day.
# A sampling can be saved without a project, assigned to one, or unlinked later.
# A project cannot be deleted while any sampling still refers to it.
#
# Testy modelu Sampling ověřují UUID, textovou reprezentaci, datum a nepovinné
# poznámky. Každé vzorkování má jedinečný referenční kód i při shodném datu.
# Vzorkování lze uložit bez projektu, později ho k projektu přiřadit nebo vazbu
# zrušit. Projekt nelze smazat, dokud je k němu přiřazené alespoň jedno vzorkování.
class SamplingModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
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
        fields = {
            "project": self.project,
            "sampling_date": date(2024, 2, 29),
            "reference_code": "TER/2024/002",
        }
        fields.update(overrides)
        return Sampling(**fields)

    def assert_field_error(self, sampling, field, code):
        with self.assertRaises(ValidationError) as error:
            sampling.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        sampling = self.make_sampling()
        self.assertIsInstance(Sampling._meta.pk, models.UUIDField)
        self.assertIsInstance(sampling.pk, uuid.UUID)
        self.assertEqual(sampling.pk.version, 4)
        self.assertNotEqual(sampling.pk, self.sampling.pk)

    def test_str_returns_reference_code(self):
        self.assertEqual(str(self.sampling), self.sampling.reference_code)

    def test_sampling_round_trip(self):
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
        for value, code in (("", "blank"), (None, "null")):
            with self.subTest(value=value):
                sampling = self.make_sampling(reference_code=value)
                self.assert_field_error(sampling, "reference_code", code)

    def test_reference_code_length_limits(self):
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
        for project in (self.other_project, None):
            with self.subTest(project=project):
                sampling = self.make_sampling(
                    project=project,
                    reference_code=self.sampling.reference_code,
                )
                self.assert_field_error(sampling, "reference_code", "unique")

    def test_database_rejects_duplicate_reference_code(self):
        for project in (self.other_project, None):
            with self.subTest(project=project):
                sampling = self.make_sampling(
                    project=project,
                    reference_code=self.sampling.reference_code,
                )
                with self.assertRaises(IntegrityError), transaction.atomic():
                    sampling.save()

    def test_sampling_date_is_required(self):
        sampling = self.make_sampling(sampling_date=None)
        self.assert_field_error(sampling, "sampling_date", "null")

    def test_invalid_sampling_date_is_rejected(self):
        sampling = self.make_sampling(sampling_date="2025-02-29")
        self.assert_field_error(sampling, "sampling_date", "invalid_date")

    def test_sampling_can_be_saved_without_project(self):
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
        field = Sampling._meta.get_field("project").formfield()
        self.assertFalse(field.required)
        self.assertIsNone(field.clean(""))

    def test_project_can_be_assigned_later(self):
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
        sampling = self.make_sampling()
        sampling.project_id = uuid.uuid4()
        self.assert_field_error(sampling, "project", "invalid")

    def test_multiple_samplings_per_project_on_same_day(self):
        sampling = self.make_sampling(sampling_date=self.sampling.sampling_date)
        sampling.full_clean()
        sampling.save()

        same_day = self.project.samplings.filter(sampling_date=sampling.sampling_date)
        self.assertCountEqual(same_day, [self.sampling, sampling])

    def test_notes_are_optional(self):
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
        sampling = self.make_sampling(notes=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            sampling.save()

    def test_changing_project_updates_reverse_relations(self):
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
        with self.assertRaises(ProtectedError) as error:
            self.project.delete()
        self.assertIn(self.sampling, error.exception.protected_objects)
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        self.assertTrue(Sampling.objects.filter(pk=self.sampling.pk).exists())

    def test_deleting_sampling_preserves_project(self):
        self.sampling.delete()
        self.assertTrue(Project.objects.filter(pk=self.project.pk).exists())
        self.assertFalse(self.project.samplings.exists())


# Test the optional many-to-many relationship between samplings and users.
# Check form input, membership changes, reverse lookups, and deletion of either
# record without losing unrelated links or records on the other side.
#
# Testy ověřují nepovinnou vazbu mezi vzorkováními a účastníky, zadávání přes
# formulář, změny seznamu účastníků a přístup ke vzorkováním uživatele.
# Smazání uživatele nebo vzorkování musí zachovat druhou stranu i ostatní vazby.
class SamplingParticipantTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.first_user = User.objects.create_user(username="jana.novakova")
        cls.second_user = User.objects.create_user(username="petr.novak")
        cls.sampling = Sampling.objects.create(
            sampling_date=date(2024, 3, 1),
            reference_code="TER/2024/003",
        )
        cls.other_sampling = Sampling.objects.create(
            sampling_date=date(2024, 3, 2),
            reference_code="TER/2024/004",
        )

    def test_sampling_can_be_saved_without_participants(self):
        form_class = modelform_factory(
            Sampling, fields=["sampling_date", "reference_code", "participants"]
        )
        form = form_class(
            data={"sampling_date": "2024-03-03", "reference_code": "TER/2024/005"}
        )
        self.assertTrue(form.is_valid(), form.errors)
        sampling = form.save()
        self.assertFalse(sampling.participants.exists())

    def test_form_saves_participants_by_uuid(self):
        form_class = modelform_factory(Sampling, fields=["participants"])
        form = form_class(
            instance=self.sampling,
            data={"participants": [str(self.first_user.pk), str(self.second_user.pk)]},
        )
        self.assertTrue(form.is_valid(), form.errors)
        form.save()

        saved = Sampling.objects.get(pk=self.sampling.pk)
        self.assertCountEqual(
            saved.participants.all(), [self.first_user, self.second_user]
        )

    def test_form_rejects_unknown_participant(self):
        form_class = modelform_factory(Sampling, fields=["participants"])
        form = form_class(
            instance=self.sampling,
            data={"participants": [str(self.first_user.pk), str(uuid.uuid4())]},
        )
        self.assertFalse(form.is_valid())
        self.assertTrue(form.has_error("participants", "invalid_choice"))

    def test_multiple_participants_can_join_one_sampling(self):
        self.sampling.participants.add(self.first_user, self.second_user)

        self.assertCountEqual(
            self.sampling.participants.all(), [self.first_user, self.second_user]
        )
        self.assertFalse(self.other_sampling.participants.exists())

    def test_user_can_participate_in_multiple_samplings(self):
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.assertCountEqual(
            self.first_user.samplings.all(), [self.sampling, self.other_sampling]
        )
        self.assertCountEqual(self.second_user.samplings.all(), [self.sampling])

    def test_adding_same_participant_twice_creates_one_link(self):
        self.sampling.participants.add(self.first_user)
        self.sampling.participants.add(self.first_user)

        self.assertCountEqual(self.sampling.participants.all(), [self.first_user])
        self.assertCountEqual(self.first_user.samplings.all(), [self.sampling])

    def test_removing_participant_preserves_other_links(self):
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.sampling.participants.remove(self.first_user)

        self.assertCountEqual(self.sampling.participants.all(), [self.second_user])
        self.assertCountEqual(self.first_user.samplings.all(), [self.other_sampling])

    def test_replacing_participants_updates_reverse_relations(self):
        self.sampling.participants.add(self.first_user)
        self.sampling.participants.set([self.second_user])

        self.assertCountEqual(self.sampling.participants.all(), [self.second_user])
        self.assertFalse(self.first_user.samplings.exists())
        self.assertCountEqual(self.second_user.samplings.all(), [self.sampling])

    def test_clearing_participants_preserves_users_and_sampling(self):
        self.sampling.participants.add(self.first_user, self.second_user)
        self.sampling.participants.clear()

        self.assertFalse(self.sampling.participants.exists())
        self.assertTrue(Sampling.objects.filter(pk=self.sampling.pk).exists())
        for user in (self.first_user, self.second_user):
            with self.subTest(user=user):
                self.assertTrue(User.objects.filter(pk=user.pk).exists())
                self.assertFalse(user.samplings.exists())

    def test_deleting_user_preserves_samplings_and_other_participants(self):
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.first_user.delete()

        self.sampling.refresh_from_db()
        self.other_sampling.refresh_from_db()
        self.assertCountEqual(self.sampling.participants.all(), [self.second_user])
        self.assertFalse(self.other_sampling.participants.exists())

    def test_deleting_sampling_preserves_users_and_other_samplings(self):
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.sampling.delete()

        self.first_user.refresh_from_db()
        self.second_user.refresh_from_db()
        self.assertCountEqual(self.first_user.samplings.all(), [self.other_sampling])
        self.assertFalse(self.second_user.samplings.exists())