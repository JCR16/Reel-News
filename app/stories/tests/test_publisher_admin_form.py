from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase
from django.utils.safestring import SafeData

from stories.forms import PublisherAdminForm
from stories.models import Publisher


class PublisherAdminFormTests(SimpleTestCase):
    """Verify normalized duplicate detection for publisher names."""

    def test_bias_source_links_urls_and_accepts_plain_text(self):
        publisher = Publisher(biassource="https://example.com/rating")
        field = PublisherAdminForm(instance=publisher)["biassource"]
        self.assertEqual(field.label, "Bias source")
        self.assertIn('href="https://example.com/rating"', str(field))
        publisher.biassource = "Editorial review"
        field = PublisherAdminForm(instance=publisher)["biassource"]
        self.assertIn('type="text"', str(field))
        self.assertNotIn("<a ", str(field))
        self.assertEqual(field.field.clean("Editorial review"), "Editorial review")

    def test_name_is_required(self):
        for data in ({}, {"name": ""}, {"name": "  \t\n "}):
            with self.subTest(data=data):
                form = PublisherAdminForm(data=data)
                self.assertTrue(form.has_error("name", "required"))

    def clean_name(self, name, publishers=(), instance=None):
        form = PublisherAdminForm(instance=instance)
        form.cleaned_data = {"name": name}
        with patch.object(Publisher.objects, "all", return_value=publishers):
            return form.clean_name()

    def clean_landingpage(self, landingpage, publishers=(), instance=None):
        form = PublisherAdminForm(instance=instance)
        form.cleaned_data = {"landingpage": landingpage}
        with patch.object(Publisher.objects, "all", return_value=publishers):
            return form.clean_landingpage()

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

        with self.assertRaises(ValidationError) as raised:
            self.clean_name("National Review", [existing])

        message = raised.exception.messages[0]
        self.assertIn(
            'A publisher named "The National Review" already exists.',
            message,
        )
        self.assertIn("View duplicate publisher", message)
        self.assertIn('target="_blank"', message)
        self.assertIn('rel="noopener noreferrer"', message)
        self.assertIsInstance(message, SafeData)

    def test_duplicate_publisher_name_is_html_escaped(self):
        existing = Publisher(
            publisherid=4,
            name="<img src=x onerror=alert(1)>",
        )

        with self.assertRaises(ValidationError) as raised:
            self.clean_name("imgsrcxonerroralert1", [existing])

        message = raised.exception.messages[0]
        self.assertIn("&lt;img", message)
        self.assertNotIn("<img", message)

    def test_nonduplicate_name_is_returned_unchanged(self):
        original_name = "  New---Journal "
        existing = Publisher(publisherid=1, name="National Review")

        result = self.clean_name(original_name, [existing])

        self.assertEqual(result, original_name)

    def test_name_that_only_partially_matches_is_not_duplicate(self):
        existing = Publisher(publisherid=1, name="Apple Insider")

        result = self.clean_name("Apple Insider Weekly", [existing])

        self.assertEqual(result, "Apple Insider Weekly")

    def test_normalized_landingpage_variations_are_duplicates(self):
        existing = Publisher(
            publisherid=2,
            name="The Wall Street Journal",
            landingpage="https://www.wsj.com/",
        )
        landingpages = (
            "http://wsj.com/markets",
            "HTTPS://WWW.WSJ.COM/about/",
            "www.WSJ.com/opinion",
        )

        for landingpage in landingpages:
            with self.subTest(landingpage=landingpage):
                with self.assertRaises(ValidationError):
                    self.clean_landingpage(landingpage, [existing])

    def test_duplicate_landingpage_error_has_safe_new_tab_link(self):
        existing = Publisher(
            publisherid=2,
            name="The Wall Street Journal",
            landingpage="https://www.wsj.com/",
        )

        with self.assertRaises(ValidationError) as raised:
            self.clean_landingpage("http://wsj.com/markets", [existing])

        message = raised.exception.messages[0]
        self.assertIn(
            'This domain is already associated with "The Wall Street Journal".',
            message,
        )
        self.assertIn("View duplicate publisher", message)
        self.assertIn('target="_blank"', message)
        self.assertIn('rel="noopener noreferrer"', message)
        self.assertIsInstance(message, SafeData)

    def test_editing_publisher_does_not_match_its_name_or_domain(self):
        existing = Publisher(
            publisherid=3,
            name="The Wall Street Journal",
            landingpage="https://www.wsj.com/",
        )

        self.assertEqual(
            self.clean_name("Wall Street Journal", [existing], instance=existing),
            "Wall Street Journal",
        )
        self.assertEqual(
            self.clean_landingpage(
                "http://wsj.com/markets",
                [existing],
                instance=existing,
            ),
            "http://wsj.com/markets",
        )

    def test_nonduplicate_landingpage_is_returned_unchanged(self):
        original_landingpage = "  HTTPS://www.newspaper.com/section  "
        existing = Publisher(
            publisherid=2,
            name="The Wall Street Journal",
            landingpage="https://www.wsj.com/",
        )

        result = self.clean_landingpage(original_landingpage, [existing])

        self.assertEqual(result, original_landingpage)
