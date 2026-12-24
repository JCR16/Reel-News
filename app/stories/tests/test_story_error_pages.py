"""Public story responses against disposable, unmanaged story tables."""
from struct import unpack
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.db import connections, router
from django.db.utils import ConnectionHandler
from django.templatetags.static import static
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils.html import escape

from stories.models import Article, Publisher, RevisionArticle, Story, StoryRevision, StoryTag, Tag


@override_settings(
    DEBUG=False,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class PublicStoryTestCase(SimpleTestCase):
    def setUp(self):
        alias = "story_error_tests"
        db = ConnectionHandler({
            "default": {},
            alias: {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        })[alias]
        connections[alias] = db
        self.addCleanup(connections.__delitem__, alias)
        self.addCleanup(db.close)
        with db.schema_editor() as editor:
            for model in (get_user_model(), Story, StoryRevision, Publisher, Article,
                          RevisionArticle, Tag, StoryTag):
                editor.create_model(model)
        self.enterContext(patch.object(router, "db_for_read", return_value=alias))
        self.stories = Story.objects.using(alias)
        self.revisions = StoryRevision.objects.using(alias)


class StoryImageAttributionTests(PublicStoryTestCase):
    def test_omitted_attribution_stays_null_when_creating_a_revision(self):
        story = self.stories.create(imageurl="https://example.com/photo.jpg")
        self.revisions.create(storyid_id=story.pk, revisionnum=1)
        story = self.stories.get(pk=story.pk)
        self.assertEqual(story.imageurl, "https://example.com/photo.jpg")
        for name in ("imagecredit", "imagesource", "imagesourceurl", "imagelicense"):
            self.assertIsNone(getattr(story, name))


class StoryErrorPageTests(PublicStoryTestCase):
    def unavailable(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "stories/error_base.html")
        html = response.content.decode()
        self.assertIn("Error 404", html)
        self.assertIn('class="navigation-pill"', html)
        self.assertIn("stories/js/navigation.js", html)
        self.assertNotIn("Private headline", html)
        self.assertNotIn('property="og:', html)
        self.assertNotIn('name="twitter:', html)
        return html

    def test_inaccessible_stories_are_indistinguishable_from_missing(self):
        for pk, status, pointer in ((1, "Draft", 1), (2, "Published", None),
                                    (3, "Published", 9), (4, "Archived", 2)):
            self.stories.create(pk=pk, status=status, publishedrevisionnum=pointer)
            for number, state in ((1, "Published"), (2, "Draft")):
                self.revisions.create(storyid_id=pk, revisionnum=number, status=state,
                                      headline="Private headline")

        for name, extra in (("story_detail", []), ("story_history", []), ("story_revision", [1])):
            missing = self.unavailable(reverse(name, args=[99, *extra]))
            self.assertIn("Story unavailable", missing)
            self.assertIn("This story may have been removed or is no longer publicly available.", missing)
            self.assertIn("Back to Feed", missing)
            self.assertNotIn("View Latest Version", missing)
            self.assertNotIn("View Story History", missing)
            for pk in range(1, 5):
                with self.subTest(route=name, story=pk):
                    self.assertEqual(self.unavailable(reverse(name, args=[pk, *extra])), missing)

    def test_public_story_versions_and_recovery_destinations(self):
        self.stories.create(pk=5, status="Published", publishedrevisionnum=4)
        for number, status, headline in (
            (1, "Published", "Earlier headline"), (2, "Draft", "Private headline"),
            (3, "Rejected", "Private headline"), (4, "Published", "Latest headline"),
        ):
            self.revisions.create(storyid_id=5, revisionnum=number, status=status, headline=headline)

        latest = reverse("story_detail", args=[5])
        history = reverse("story_history", args=[5])
        missing = self.unavailable(reverse("story_revision", args=[5, 99]))
        self.assertIn("Version unavailable", missing)
        self.assertIn("This version of the story could not be found. "
                      "You can still explore its latest published version.", missing)
        self.assertIn(f'class="primary" href="{latest}">View Latest Version</a>', missing)
        self.assertIn(f'href="{history}">View Story History</a>', missing)
        for number in (2, 3):
            self.assertEqual(self.unavailable(reverse("story_revision", args=[5, number])), missing)

        for url, headline in ((latest, "Latest headline"), (history, "Latest headline"),
                              (reverse("story_revision", args=[5, 1]), "Earlier headline"),
                              (reverse("story_revision", args=[5, 4]), "Latest headline")):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertContains(response, headline)
                self.assertNotContains(response, "Private headline")

    def test_unmatched_story_path_keeps_generic_page(self):
        response = self.client.get("/stories/not-an-id/")
        self.assertContains(response, "Page not found", status_code=404)


@override_settings(ALLOWED_HOSTS=["news.example.com", "localhost"])
class SharePreviewTests(PublicStoryTestCase):
    fallback = "stories/images/reel-news-preview.png"
    origin = "https://news.example.com"
    image = "https://images.example.com/story.jpg?w=1200&h=630"

    def setUp(self):
        super().setUp()
        self.stories.create(pk=7, status="Published", imageurl=self.image,
                            publishedrevisionnum=2, currentrevisionnum=4)
        for number, status, headline, summary in (
            (1, "Published", "Earlier story", "Original summary"),
            (2, "Published", 'News "today" & <tomorrow>', "Today's\n  news & more"),
            (3, "Rejected", "Private rejection", "Private notes"),
            (4, "Draft", "Private draft", "Private changes"),
        ):
            self.revisions.create(storyid_id=7, revisionnum=number, status=status,
                                  headline=headline, summary=summary)

    def preview(self, path, share_path=None):
        response = self.client.get(path + "?from=saved&utm_source=test",
                                   HTTP_HOST="news.example.com", HTTP_X_FORWARDED_PROTO="https")
        self.assertEqual(response.status_code, 200)
        html = response.content.decode()
        self.assertNotIn("Private", html)
        self.assertIn(f'data-share-url="{share_path or path}"', html)
        return html.split("</head>")[0]

    def assert_card(self, head, url, kind, title, description, image):
        self.assertIn(f'<link rel="canonical" href="{url}">', head)
        self.assertIn(f'property="og:url" content="{url}"', head)
        self.assertIn(f'property="og:type" content="{kind}"', head)
        self.assertIn('property="og:site_name" content="Reel News"', head)
        self.assertIn('name="twitter:card" content="summary_large_image"', head)
        for field, value in (("title", title), ("description", description), ("image", image)):
            for prefix in ('property="og', 'name="twitter'):
                self.assertIn(f'{prefix}:{field}" content="{escape(value)}"', head)
        self.assertNotIn("article:published_time", head)
        self.assertNotIn("article:modified_time", head)

    def test_current_story_and_explicit_current_revision_share_clean_url(self):
        latest = reverse("story_detail", args=[7])
        for path in (latest, reverse("story_revision", args=[7, 2])):
            with self.subTest(path=path):
                head = self.preview(path, latest)
                self.assert_card(head, self.origin + latest, "article", 'News "today" & <tomorrow>',
                                 "Today's news & more", self.image)

    def test_archived_historical_revision_uses_its_own_content_and_url(self):
        self.stories.update(status="Archived")
        path = reverse("story_revision", args=[7, 1])
        self.assert_card(self.preview(path), self.origin + path, "article", "Earlier story",
                         "Original summary", self.image)

    def test_long_preview_summary_is_shortened(self):
        summary = "A long public summary. " * 20
        self.revisions.filter(revisionnum=2).update(summary=summary)
        head = self.preview(reverse("story_detail", args=[7]))
        self.assertIn(f'property="og:description" content="{summary[:199]}…"', head)

    def test_missing_and_unusable_images_use_static_fallback(self):
        for image in (None, "", "not a URL", "javascript:alert(1)", "https://127.0.0.1/a",
                      "https://[::1]/a", "https://user:pass@example.com/a", "http://example.com/a"):
            with self.subTest(image=image):
                self.stories.update(imageurl=image)
                head = self.preview(reverse("story_detail", args=[7]))
                self.assertIn(f'property="og:image" content="{self.origin}{static(self.fallback)}"', head)

    def test_generic_feed_uses_local_origin_and_real_png(self):
        with open(finders.find(self.fallback), "rb") as image:
            self.assertEqual(image.read(8), b"\x89PNG\r\n\x1a\n")
            image.seek(16)
            self.assertEqual(unpack(">II", image.read(8)), (1200, 630))
        response = self.client.get("/?from=story", HTTP_HOST="localhost:8000")
        self.assertEqual(response.status_code, 200)
        head = response.content.decode().split("</head>")[0]
        self.assert_card(head, "http://localhost:8000/", "website", "Reel News",
                         "Explore the latest stories, their sources, and published updates on Reel News.",
                         "http://localhost:8000" + static(self.fallback))
