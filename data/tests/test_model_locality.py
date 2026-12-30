import uuid

from django.contrib.gis.db import models
from django.contrib.gis.geos import MultiPolygon, Point, Polygon
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from ..models import Locality, WaterbodyType


class LocalityModelTests(TestCase):
    """Check locality identifiers, names, notes, and water body classifications."""

    @classmethod
    def setUpTestData(cls):
        """Create two water body types and a locality with a source identifier."""
        cls.pond = WaterbodyType.objects.create(name="Rybník")
        cls.pool = WaterbodyType.objects.create(name="Tůň")
        cls.locality = Locality.objects.create(
            original_id=101,
            name="Horní rybník",
            waterbody_type=cls.pond,
        )

    def make_locality(self, **overrides):
        """Build an unsaved locality with optional field overrides."""
        fields = {"name": "Dolní rybník", "waterbody_type": self.pond}
        fields.update(overrides)
        return Locality(**fields)

    def assert_field_error(self, locality, field, code):
        """Require the expected error code on the given locality field alone."""
        with self.assertRaises(ValidationError) as error:
            locality.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Assign a new locality a distinct UUIDv4 before saving."""
        locality = self.make_locality()
        self.assertIsInstance(Locality._meta.pk, models.UUIDField)
        self.assertIsInstance(locality.pk, uuid.UUID)
        self.assertEqual(locality.pk.version, 4)
        self.assertNotEqual(locality.pk, self.locality.pk)

    def test_str_returns_name(self):
        """Display the locality name as its string representation."""
        self.assertEqual(str(self.locality), self.locality.name)

    def test_only_name_and_waterbody_type_are_required(self):
        """Save a locality with only a name and type and check the default values."""
        locality = self.make_locality()
        original_pk = locality.pk
        locality.full_clean()
        locality.save()

        saved = Locality.objects.get(pk=original_pk)
        self.assertEqual(saved.name, "Dolní rybník")
        self.assertEqual(saved.waterbody_type, self.pond)
        self.assertIsNone(saved.original_id)
        self.assertIsNone(saved.boundary)
        self.assertEqual(saved.notes, "")

    def test_optional_form_fields(self):
        """Allow forms to omit the original ID, boundary, and notes."""
        for field in ("original_id", "boundary", "notes"):
            with self.subTest(field=field):
                form_field = Locality._meta.get_field(field).formfield()
                self.assertFalse(form_field.required)

    def test_name_is_required(self):
        """Reject blank and null locality names."""
        for value, code in (("", "blank"), (None, "null")):
            with self.subTest(value=value):
                self.assert_field_error(self.make_locality(name=value), "name", code)

    def test_name_length_limits(self):
        """Store names of 1 and 255 characters and reject a 256-character name."""
        for length in (1, 255):
            with self.subTest(length=length):
                name = "Ž" * length
                locality = self.make_locality(name=name)
                locality.full_clean()
                locality.save()
                locality.refresh_from_db()
                self.assertEqual(locality.name, name)

        locality = self.make_locality(name="A" * 256)
        self.assert_field_error(locality, "name", "max_length")

    def test_names_can_repeat_within_one_waterbody_type(self):
        """Allow two localities of the same type to share a name."""
        locality = self.make_locality(name=self.locality.name, original_id=102)
        locality.full_clean()
        locality.save()

        matches = self.pond.localities.filter(name=self.locality.name)
        self.assertCountEqual(matches, [self.locality, locality])

    def test_multiple_localities_can_omit_original_id(self):
        """Allow multiple localities to have a null original ID."""
        first = self.make_locality()
        second = self.make_locality(name="Prostřední rybník", original_id=None)
        for locality in (first, second):
            locality.full_clean()
            locality.save()

        without_id = self.pond.localities.filter(original_id__isnull=True)
        self.assertCountEqual(without_id, [first, second])

    def test_zero_is_a_valid_original_id(self):
        """Store and retrieve zero as a valid original ID."""
        locality = self.make_locality(original_id=0)
        locality.full_clean()
        locality.save()
        locality.refresh_from_db()
        self.assertEqual(locality.original_id, 0)

    def test_negative_original_id_fails_validation(self):
        """Report a minimum value error for a negative original ID."""
        locality = self.make_locality(original_id=-1)
        self.assert_field_error(locality, "original_id", "min_value")

    def test_database_rejects_negative_original_id(self):
        """Reject negative original IDs in the database without model validation."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_locality(original_id=-1).save()

    def test_duplicate_original_id_fails_validation(self):
        """Reject a reused original ID even across different water body types."""
        locality = self.make_locality(
            original_id=self.locality.original_id, waterbody_type=self.pool
        )
        self.assert_field_error(locality, "original_id", "unique")

    def test_database_rejects_duplicate_original_id(self):
        """Enforce unique original IDs in the database across water body types."""
        locality = self.make_locality(
            original_id=self.locality.original_id, waterbody_type=self.pool
        )
        with self.assertRaises(IntegrityError), transaction.atomic():
            locality.save()

    def test_notes_can_be_saved_and_cleared(self):
        """Preserve multiline notes with diacritics and allow them to be cleared."""
        notes = "Mělká zátoka na severním břehu.\nPřístup po hrázi."
        locality = self.make_locality(notes=notes)
        locality.full_clean()
        locality.save()
        locality.refresh_from_db()
        self.assertEqual(locality.notes, notes)

        locality.notes = ""
        locality.full_clean()
        locality.save(update_fields=["notes"])
        locality.refresh_from_db()
        self.assertEqual(locality.notes, "")

    def test_database_rejects_null_notes(self):
        """Reject SQL NULL in the locality notes column when saving directly."""
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_locality(notes=None).save()

    def test_waterbody_type_is_required(self):
        """Reject a locality without a water body type."""
        locality = self.make_locality(waterbody_type=None)
        self.assert_field_error(locality, "waterbody_type", "null")

    def test_unknown_waterbody_type_is_rejected(self):
        """Reject a UUID that does not identify an existing water body type."""
        locality = self.make_locality()
        locality.waterbody_type_id = uuid.uuid4()
        self.assert_field_error(locality, "waterbody_type", "invalid")

    def test_changing_waterbody_type_updates_reverse_relations(self):
        """Update both types' locality lists when reclassifying a locality."""
        locality = self.make_locality(original_id=102)
        locality.save()
        self.assertCountEqual(self.pond.localities.all(), [self.locality, locality])
        self.assertFalse(self.pool.localities.exists())

        locality.waterbody_type = self.pool
        locality.full_clean()
        locality.save(update_fields=["waterbody_type"])

        self.assertCountEqual(self.pond.localities.all(), [self.locality])
        self.assertCountEqual(self.pool.localities.all(), [locality])

    def test_waterbody_type_in_use_cannot_be_deleted(self):
        """Block deletion of a type in use and preserve the linked locality."""
        with self.assertRaises(ProtectedError) as error:
            self.pond.delete()
        self.assertIn(self.locality, error.exception.protected_objects)
        self.assertTrue(WaterbodyType.objects.filter(pk=self.pond.pk).exists())
        self.assertTrue(Locality.objects.filter(pk=self.locality.pk).exists())

    def test_deleting_locality_preserves_waterbody_type(self):
        """Keep the water body type after deleting its last locality."""
        self.locality.delete()
        self.assertTrue(WaterbodyType.objects.filter(pk=self.pond.pk).exists())
        self.assertFalse(self.pond.localities.exists())


class LocalityBoundaryTests(TestCase):
    """Check polygon storage and spatial queries in S-JTSK / Krovak East North."""

    @classmethod
    def setUpTestData(cls):
        """Create a pond locality without an initial boundary."""
        cls.locality = Locality.objects.create(
            name="Rybník s ostrovem",
            waterbody_type=WaterbodyType.objects.create(name="Rybník"),
        )

    @staticmethod
    def make_boundary():
        """Build an EPSG:5514 pond polygon with a hole representing an island."""
        exterior = (
            (-745000, -1045000),
            (-744900, -1045000),
            (-744900, -1044900),
            (-745000, -1044900),
            (-745000, -1045000),
        )
        island = (
            (-744960, -1044960),
            (-744960, -1044940),
            (-744940, -1044940),
            (-744940, -1044960),
            (-744960, -1044960),
        )
        return Polygon(exterior, island, srid=5514)

    def test_boundary_is_polygon_in_s_jtsk(self):
        """Require a polygon field with SRID 5514 for the locality boundary."""
        field = Locality._meta.get_field("boundary")
        self.assertIsInstance(field, models.PolygonField)
        self.assertEqual(field.srid, 5514)

    def test_polygon_round_trip_preserves_geometry_and_srid(self):
        """Preserve the polygon, its interior ring, and SRID 5514 after saving."""
        boundary = self.make_boundary()
        self.locality.boundary = boundary
        self.locality.full_clean()
        self.locality.save(update_fields=["boundary"])

        saved = Locality.objects.get(pk=self.locality.pk)
        self.assertIsInstance(saved.boundary, Polygon)
        self.assertEqual(saved.boundary.srid, 5514)
        self.assertEqual(saved.boundary.num_interior_rings, 1)
        self.assertTrue(saved.boundary.equals(boundary))

    def test_boundary_can_be_cleared(self):
        """Remove an existing boundary and reload the locality with no geometry."""
        self.locality.boundary = self.make_boundary()
        self.locality.save(update_fields=["boundary"])
        self.locality.boundary = None
        self.locality.full_clean()
        self.locality.save(update_fields=["boundary"])
        self.locality.refresh_from_db()
        self.assertIsNone(self.locality.boundary)

    def test_boundary_form_rejects_other_geometry_types(self):
        """Accept a polygon in the form and reject a point or multipolygon."""
        field = Locality._meta.get_field("boundary").formfield()
        self.assertIsInstance(field.clean(self.make_boundary()), Polygon)
        point = Point(-744980, -1044980, srid=5514)
        multipolygon = MultiPolygon(self.make_boundary(), srid=5514)
        for geometry in (point, multipolygon):
            with self.subTest(geometry_type=geometry.geom_type):
                with self.assertRaises(ValidationError):
                    field.clean(geometry)

    def test_spatial_lookup_excludes_island_and_surroundings(self):
        """Match only the water point, excluding the island and the shore."""
        self.locality.boundary = self.make_boundary()
        self.locality.save(update_fields=["boundary"])

        cases = (
            ("water", Point(-744980, -1044980, srid=5514), True),
            ("island", Point(-744950, -1044950, srid=5514), False),
            ("outside", Point(-744850, -1044950, srid=5514), False),
        )
        for location, point, expected in cases:
            with self.subTest(location=location):
                matches = Locality.objects.filter(
                    pk=self.locality.pk, boundary__contains=point
                )
                self.assertEqual(matches.exists(), expected)
