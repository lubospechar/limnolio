import uuid
from datetime import date

from django.contrib.gis.db import models
from django.contrib.gis.geos import LineString, Point
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from ..models import Locality, Sample, Sampling, WaterbodyType


class SampleModelTests(TestCase):
    """Check sample identifiers, relationships, sampling sites, and coordinates.
    Ověření identifikátorů vzorků, vazeb, odběrových míst a souřadnic.
    """

    @classmethod
    def setUpTestData(cls):
        """Create two sampling events, two localities, and one sample."""
        waterbody_type = WaterbodyType.objects.create(name="Rybník")
        cls.locality = Locality.objects.create(
            name="Horní rybník", waterbody_type=waterbody_type
        )
        cls.other_locality = Locality.objects.create(
            name="Dolní rybník", waterbody_type=waterbody_type
        )
        cls.sampling = Sampling.objects.create(
            sampling_date=date(2025, 5, 10), reference_code="TER/2025/001"
        )
        cls.other_sampling = Sampling.objects.create(
            sampling_date=date(2025, 6, 12), reference_code="TER/2025/002"
        )
        cls.sample = Sample.objects.create(
            original_id=101, sampling=cls.sampling, locality=cls.locality
        )

    def make_sample(self, **overrides):
        """Build an unsaved sample with optional field overrides."""
        fields = {
            "original_id": 102,
            "sampling": self.sampling,
            "locality": self.locality,
        }
        fields.update(overrides)
        return Sample(**fields)

    def assert_field_error(self, sample, field, code):
        """Require the expected validation error on the specified field alone."""
        with self.assertRaises(ValidationError) as error:
            sample.full_clean()

        errors = error.exception.error_dict
        self.assertEqual(set(errors), {field})
        self.assertIn(code, [item.code for item in errors[field]])

    def test_primary_key_is_uuid(self):
        """Assign a distinct UUIDv4 primary key before the first save."""
        sample = self.make_sample()
        self.assertIsInstance(Sample._meta.pk, models.UUIDField)
        self.assertIsInstance(sample.pk, uuid.UUID)
        self.assertEqual(sample.pk.version, 4)
        self.assertNotEqual(sample.pk, self.sample.pk)

    def test_str_with_sampling_site(self):
        sample = self.make_sample(sampling_site="Horní rybník 1 - Hráz")
        self.assertEqual(str(sample), "102 - Horní rybník 1 - Hráz")

    def test_str_without_sampling_site(self):
        self.assertEqual(str(self.sample), "101 - Horní rybník")

    def test_required_fields(self):
        """Reject a missing original ID, sampling event, or locality."""
        for field in ("original_id", "sampling", "locality"):
            with self.subTest(field=field):
                sample = self.make_sample(**{field: None})
                self.assert_field_error(sample, field, "null")

    def test_zero_original_id(self):
        """Accept zero as an original ID and preserve it after saving."""
        sample = self.make_sample(original_id=0)
        sample.full_clean()
        sample.save()
        sample.refresh_from_db()
        self.assertEqual(sample.original_id, 0)

    def test_negative_original_id(self):
        """Report a minimum value error for a negative original ID."""
        sample = self.make_sample(original_id=-1)
        self.assert_field_error(sample, "original_id", "min_value")

    def test_duplicate_original_id(self):
        """Reject a reused ID even at a different event and locality."""
        sample = self.make_sample(
            original_id=self.sample.original_id,
            sampling=self.other_sampling,
            locality=self.other_locality,
        )
        self.assert_field_error(sample, "original_id", "unique")

    def test_database_rejects_invalid_ids(self):
        """Enforce nonnegative and unique original IDs without full_clean()."""
        for original_id in (-1, self.sample.original_id):
            with self.subTest(original_id=original_id):
                sample = self.make_sample(
                    original_id=original_id,
                    sampling=self.other_sampling,
                    locality=self.other_locality,
                )
                with self.assertRaises(IntegrityError), transaction.atomic():
                    sample.save()

    def test_unknown_relations(self):
        """Reject UUIDs that do not identify a sampling event or locality."""
        for field in ("sampling", "locality"):
            with self.subTest(field=field):
                sample = self.make_sample()
                setattr(sample, f"{field}_id", uuid.uuid4())
                self.assert_field_error(sample, field, "invalid")

    def test_shared_relations(self):
        """Allow two samples from the same event at the same locality."""
        sample = self.make_sample(sampling_site="Horní rybník 1 - Hráz")
        sample.full_clean()
        sample.save()

        self.assertCountEqual(self.sampling.samples.all(), [self.sample, sample])
        self.assertCountEqual(self.locality.samples.all(), [self.sample, sample])

    def test_reassign_relations(self):
        """Update both reverse lookups when a sample changes event and locality."""
        self.sample.sampling = self.other_sampling
        self.sample.locality = self.other_locality
        self.sample.full_clean()
        self.sample.save(update_fields=["sampling", "locality"])

        self.assertFalse(self.sampling.samples.exists())
        self.assertFalse(self.locality.samples.exists())
        self.assertCountEqual(self.other_sampling.samples.all(), [self.sample])
        self.assertCountEqual(self.other_locality.samples.all(), [self.sample])

    def test_sampling_is_protected(self):
        """Prevent deletion of a sampling event that still has a sample."""
        with self.assertRaises(ProtectedError) as error:
            self.sampling.delete()
        self.assertIn(self.sample, error.exception.protected_objects)

    def test_locality_is_protected(self):
        """Prevent deletion of a locality that still has a sample."""
        with self.assertRaises(ProtectedError) as error:
            self.locality.delete()
        self.assertIn(self.sample, error.exception.protected_objects)

    def test_deleting_sample_preserves_parents(self):
        """Keep the sampling event and locality after deleting their sample."""
        self.sample.delete()
        self.sampling.refresh_from_db()
        self.locality.refresh_from_db()
        self.assertFalse(self.sampling.samples.exists())
        self.assertFalse(self.locality.samples.exists())

    def test_optional_fields(self):
        """Allow blank form fields and save a sample without a sampling site or point."""
        for field in ("sampling_site", "point"):
            with self.subTest(field=field):
                self.assertFalse(Sample._meta.get_field(field).formfield().required)

        sample = self.make_sample()
        sample.full_clean()
        sample.save()
        sample.refresh_from_db()
        self.assertEqual(sample.sampling_site, "")
        self.assertIsNone(sample.point)

    def test_full_sampling_site(self):
        sample = self.make_sample(sampling_site="Horní rybník 1 - Hráz")
        sample.full_clean()
        sample.save()
        sample.refresh_from_db()

        self.assertEqual(sample.sampling_site, "Horní rybník 1 - Hráz")
        self.assertEqual(sample.locality, self.locality)
        self.assertEqual(sample.locality.name, "Horní rybník")

    def test_sampling_site_length(self):
        """Preserve 255 Unicode characters and reject a 256th character."""
        sample = self.make_sample(sampling_site="Ž" * 255)
        sample.full_clean()
        sample.save()
        sample.refresh_from_db()
        self.assertEqual(sample.sampling_site, "Ž" * 255)

        sample.sampling_site = "Ž" * 256
        self.assert_field_error(sample, "sampling_site", "max_length")

    def test_null_sampling_site(self):
        """Reject SQL NULL in the sampling site column when saving directly."""
        sample = self.make_sample(sampling_site=None)
        with self.assertRaises(IntegrityError), transaction.atomic():
            sample.save()

    def test_point_field(self):
        """Require a PointField in S-JTSK / Krovak East North (EPSG:5514)."""
        field = Sample._meta.get_field("point")
        self.assertIsInstance(field, models.PointField)
        self.assertEqual(field.srid, 5514)

    def test_point_round_trip(self):
        """Preserve both coordinates and SRID 5514 when reloading a sample."""
        point = Point(-745000.50, -1045000.25, srid=5514)
        sample = self.make_sample(point=point)
        sample.full_clean()
        sample.save()

        saved = Sample.objects.get(pk=sample.pk)
        self.assertIsInstance(saved.point, Point)
        self.assertEqual(saved.point.srid, 5514)
        self.assertEqual(saved.point.coords, point.coords)

    def test_clear_point(self):
        """Clear a stored point without deleting the sample."""
        self.sample.point = Point(-745000, -1045000, srid=5514)
        self.sample.save(update_fields=["point"])
        self.sample.point = None
        self.sample.full_clean()
        self.sample.save(update_fields=["point"])
        self.sample.refresh_from_db()
        self.assertIsNone(self.sample.point)

    def test_invalid_geometry(self):
        """Accept a point and reject a line in the sample's geometry form field."""
        field = Sample._meta.get_field("point").formfield()
        point = Point(-745000, -1045000, srid=5514)
        line = LineString((-745000, -1045000), (-745010, -1045010), srid=5514)

        self.assertIsInstance(field.clean(point), Point)
        with self.assertRaises(ValidationError):
            field.clean(line)
