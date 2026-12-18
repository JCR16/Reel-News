from unittest.mock import patch

from django.test import SimpleTestCase

from stories.forms import PublisherAdminForm
from stories.models import Publisher


class PublisherLocationTests(SimpleTestCase):
    def test_formatted_location(self):
        cases = (
            ("Seattle", "Washington", "US", "Washington, USA"),
            ("Seattle", None, "US", "Seattle, USA"),
            ("Washington", "District of Columbia", "US", "Washington, D.C., USA"),
            (None, None, "US", "USA"),
            ("London", "England", "GB", "London, UK"),
            (None, None, "GB", "UK"),
            ("Toronto", "Ontario", "CA", "Toronto, Canada"),
            ("", "Ontario", "CA", "Ontario, Canada"),
            (None, None, "CA", "Canada"),
            (None, None, None, ""),
        )
        for city, region, country, expected in cases:
            with self.subTest(expected=expected):
                publisher = Publisher(city=city, region=region, country=country, location="Old")
                self.assertEqual(publisher.formatted_location, expected)
                self.assertEqual(publisher.country, country)
                self.assertEqual(publisher.region, region)

    def test_country_dropdown_uses_full_names(self):
        choices = dict(PublisherAdminForm().fields["country"].choices)
        self.assertEqual(choices["US"], "United States")
        self.assertTrue(choices["GB"].startswith("United Kingdom"))

    @patch.object(Publisher.objects, "all", return_value=[])
    def test_country_required_for_each_location_part(self, publishers):
        for data in ({"city": "Toronto"}, {"region": "Ontario"}, {"country": "ZZ"}):
            with self.subTest(data=data):
                form = PublisherAdminForm(data={"name": "Example", **data})
                self.assertEqual(list(form.errors), ["country"])

    @patch.object(Publisher.objects, "all", return_value=[])
    def test_optional_fields_and_country_code(self, publishers):
        form = PublisherAdminForm(data={"name": "Example"})
        self.assertNotIn("location", form.fields)
        self.assertTrue(form.is_valid(), form.errors)
        form = PublisherAdminForm(data={"name": "Example", "country": "CA", "city": "Toronto"})
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.save(commit=False).country, "CA")
