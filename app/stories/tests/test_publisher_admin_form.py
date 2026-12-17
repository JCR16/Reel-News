from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from stories.forms import PublisherAdminForm
from stories.models import Publisher


class PublisherAdminFormTests(SimpleTestCase):
    """Verify normalized duplicate detection for publisher names."""

    def clean_name(self, name, publishers=(), instance=None):
        form = PublisherAdminForm(instance=instance)
        form.cleaned_data = {"name": name}
        with patch.object(Publisher.objects, "all", return_value=publishers):
            return form.clean_name()

    def test_normalized_name_variations_are_duplicates(self):
        cases = (
            ("national review", "National Review"),
            ("  NATIONAL   REVIEW  ", "National Review"),
            ("National-Review!", "National Review"),
            ("The National Review", "National Review"),
            ("AppleInsider", "Apple Insider"),
        )

        for submitted_name, existing_name in cases:
            with self.subTest(submitted_name=submitted_name):
                existing = Publisher(publisherid=1, name=existing_name)
                with self.assertRaises(ValidationError):
                    self.clean_name(submitted_name, [existing])

    def test_duplicate_error_includes_existing_publisher_name(self):
        existing = Publisher(publisherid=1, name="The National Review")

        with self.assertRaisesMessage(
            ValidationError,
            'A publisher named "The National Review" already exists.',
        ):
            self.clean_name("National Review", [existing])

    def test_editing_publisher_does_not_match_itself(self):
        existing = Publisher(publisherid=1, name="National Review")

        result = self.clean_name(
            "The National Review",
            [existing],
            instance=existing,
        )

        self.assertEqual(result, "The National Review")

    def test_nonduplicate_name_is_returned_unchanged(self):
        original_name = "  New---Journal "
        existing = Publisher(publisherid=1, name="National Review")

        result = self.clean_name(original_name, [existing])

        self.assertEqual(result, original_name)

    def test_name_that_only_partially_matches_is_not_duplicate(self):
        existing = Publisher(publisherid=1, name="Apple Insider")

        result = self.clean_name("Apple Insider Weekly", [existing])

        self.assertEqual(result, "Apple Insider Weekly")
