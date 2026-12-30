import uuid
from datetime import date

from django.contrib.auth import get_user_model
from django.forms import modelform_factory
from django.test import TestCase

from ..models import Sampling

User = get_user_model()


class SamplingParticipantTests(TestCase):
    """Check participation in sampling events through forms and model relationships."""

    @classmethod
    def setUpTestData(cls):
        """Create two users and two sampling events with no participants."""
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
        """Save a new sampling form with the participant selection omitted."""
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
        """Link both users selected by UUID in the sampling form."""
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
        """Reject a selection containing both a known and an unknown user UUID."""
        form_class = modelform_factory(Sampling, fields=["participants"])
        form = form_class(
            instance=self.sampling,
            data={"participants": [str(self.first_user.pk), str(uuid.uuid4())]},
        )
        self.assertFalse(form.is_valid())
        self.assertTrue(form.has_error("participants", "invalid_choice"))

    def test_multiple_participants_can_join_one_sampling(self):
        """Add two users to one event without changing the other event."""
        self.sampling.participants.add(self.first_user, self.second_user)

        self.assertCountEqual(
            self.sampling.participants.all(), [self.first_user, self.second_user]
        )
        self.assertFalse(self.other_sampling.participants.exists())

    def test_user_can_participate_in_multiple_samplings(self):
        """Return each user's own events when one user participates in both."""
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.assertCountEqual(
            self.first_user.samplings.all(), [self.sampling, self.other_sampling]
        )
        self.assertCountEqual(self.second_user.samplings.all(), [self.sampling])

    def test_adding_same_participant_twice_creates_one_link(self):
        """Keep just one link in both directions after adding a user twice."""
        self.sampling.participants.add(self.first_user)
        self.sampling.participants.add(self.first_user)

        self.assertCountEqual(self.sampling.participants.all(), [self.first_user])
        self.assertCountEqual(self.first_user.samplings.all(), [self.sampling])

    def test_removing_participant_preserves_other_links(self):
        """Remove one link without affecting other users or events."""
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.sampling.participants.remove(self.first_user)

        self.assertCountEqual(self.sampling.participants.all(), [self.second_user])
        self.assertCountEqual(self.first_user.samplings.all(), [self.other_sampling])

    def test_replacing_participants_updates_reverse_relations(self):
        """Replace the participant list and update both users' event lists."""
        self.sampling.participants.add(self.first_user)
        self.sampling.participants.set([self.second_user])

        self.assertCountEqual(self.sampling.participants.all(), [self.second_user])
        self.assertFalse(self.first_user.samplings.exists())
        self.assertCountEqual(self.second_user.samplings.all(), [self.sampling])

    def test_clearing_participants_preserves_users_and_sampling(self):
        """Clear every participation link while keeping both users and the event."""
        self.sampling.participants.add(self.first_user, self.second_user)
        self.sampling.participants.clear()

        self.assertFalse(self.sampling.participants.exists())
        self.assertTrue(Sampling.objects.filter(pk=self.sampling.pk).exists())
        for user in (self.first_user, self.second_user):
            with self.subTest(user=user):
                self.assertTrue(User.objects.filter(pk=user.pk).exists())
                self.assertFalse(user.samplings.exists())

    def test_deleting_user_preserves_samplings_and_other_participants(self):
        """Keep both events and the remaining participant after deleting a user."""
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.first_user.delete()

        self.sampling.refresh_from_db()
        self.other_sampling.refresh_from_db()
        self.assertCountEqual(self.sampling.participants.all(), [self.second_user])
        self.assertFalse(self.other_sampling.participants.exists())

    def test_deleting_sampling_preserves_users_and_other_samplings(self):
        """Keep both users and their other links after deleting an event."""
        self.sampling.participants.add(self.first_user, self.second_user)
        self.other_sampling.participants.add(self.first_user)

        self.sampling.delete()

        self.first_user.refresh_from_db()
        self.second_user.refresh_from_db()
        self.assertCountEqual(self.first_user.samplings.all(), [self.other_sampling])
        self.assertFalse(self.second_user.samplings.exists())
