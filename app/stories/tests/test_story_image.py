from unittest.mock import patch

from django.contrib.admin import AdminSite
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, override_settings

from stories.admin import StoryAdmin
from stories.forms import StoryAdminForm
from stories.models import Story


@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class PublicImageTests(SimpleTestCase):
    def render(self, creator="", source="", page="", license_name="", image="https://cdn.example.com/a.jpg", historical=False):
        story = Story(pk=1, imageurl=image, imagecredit=creator, imagesource=source,
                      imagesourceurl=page, imagelicense=license_name)
        html = render_to_string("stories/detail.html", {
            "story": story, "revision": {"revisionnum": 1}, "is_historical": historical,
        })
        return html.split("<article>")[1].split('class="story-overview"')[0]

    def test_attribution_combinations(self):
        for historical in (False, True):
            for creator, source, expected in (
                ("Alex", "Agency", "Photo by Alex on Agency"), ("Alex", "", "Photo by Alex"),
                ("", "Agency", "Image: Agency"), ("", "", ""),
            ):
                for page in ("", "https://example.com/photo", "http://example.com/photo"):
                    with self.subTest(historical=historical, expected=expected, page=page):
                        html = self.render(creator, source, page, historical=historical)
                        self.assertEqual("story-image-credit" in html, bool(expected or page))
                        self.assertEqual("<a " in html, bool(page))
                        if page:
                            self.assertIn('class="credit-camera"', html)
                            self.assertEqual('class="credit-provider"' in html, bool(source))
                            if source:
                                self.assertIn(f'<span class="credit-provider">{source}</span>', html)
                            self.assertIn(f'href="{page}" target="_blank" rel="noopener noreferrer"', html)
                            self.assertIn(expected or "View original image", html)
                            self.assertIn("opens in a new tab", html)
                        elif expected:
                            self.assertIn(expected, html)

    def test_unsafe_urls_missing_image_and_escaping(self):
        for page in ("javascript:alert(1)", "//example.com", "ftp://example.com", "bad url"):
            self.assertNotIn("story-image-credit", self.render(" ", "", page))
            self.assertNotIn("<a ", self.render("Alex", "", page))
        self.assertNotIn("story-image-credit", self.render("Alex", "Agency", image=None))
        html = self.render("<Alex>", "A & B", "https://example.com/a?b=1&c=2", "CC <BY>")
        self.assertIn("Photo by &lt;Alex&gt; on A &amp; B", html)
        self.assertIn("CC &lt;BY&gt;", html)
        self.assertIn("b=1&amp;c=2", html)
        self.assertNotIn("story-image-credit", self.render(source="https://example.com/page"))


class StoryImageTests(SimpleTestCase):
    def test_image_section_order_and_permissions(self):
        admin = StoryAdmin(Story, AdminSite())
        request = RequestFactory().get("/")
        with patch.object(admin, "has_change_permission", return_value=False):
            sections = admin.get_fieldsets(request, Story(pk=1))
        self.assertEqual([name for name, _ in sections[:2]], ["Story Information", "Story Image"])
        self.assertNotIn("imageurl", sections[0][1]["fields"])
        self.assertEqual(sections[1][1]["fields"], ["imageurl", *StoryAdminForm.attribution_fields])
        self.assertNotIn("Story Image Credits", dict(sections))
        self.assertIn("confirm_attribution", dict(admin.fieldsets)["Story Image"]["fields"])

    def submit(self, **data):
        story = Story(imageurl="https://example.com/old.jpg", imagecredit="Alice",
                      imagesource="Agency", imagesourceurl="https://example.com/page",
                      imagelicense="CC BY")
        return StoryAdminForm(data, instance=story)

    def test_optional_http_page(self):
        field = StoryAdminForm.base_fields["imagesourceurl"]
        self.assertEqual(field.widget.input_type, "url")
        for page in ("", "https://example.com/page", "http://example.com/page"):
            self.assertTrue(StoryAdminForm({"imagesourceurl": page}).is_valid())
        for page in ("example.com", "ftp://example.com/photo", "javascript:alert(1)"):
            self.assertIn("imagesourceurl", self.submit(imagesourceurl=page).errors)

    def test_replacement_requires_update_clear_or_confirmation(self):
        url = "https://example.com/new.jpg"
        self.assertIn("confirm_attribution", self.submit(imageurl=url).errors)
        for changes in ({"confirm_attribution": "on"}, {"imagecredit": "Bob"},
                        dict.fromkeys(StoryAdminForm.attribution_fields, "")):
            form = self.submit(imageurl=url, **changes)
            self.assertTrue(form.is_valid(), form.errors)
            self.assertEqual(form.save(commit=False).imageurl, url)

    def test_removal_clears_all_attribution(self):
        story = self.submit(imageurl="", confirm_attribution="on").save(commit=False)
        for name in StoryAdminForm.attribution_fields:
            self.assertIsNone(getattr(story, name))

    def test_unrelated_edit_keeps_attribution(self):
        story = self.submit(status="Archived").save(commit=False)
        self.assertEqual(story.imagecredit, "Alice")
        self.assertEqual(story.imagesourceurl, "https://example.com/page")
