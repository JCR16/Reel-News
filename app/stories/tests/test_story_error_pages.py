"""Public story recovery pages against disposable, unmanaged story tables."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connections, router
from django.db.utils import ConnectionHandler
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from stories.models import Article, Publisher, RevisionArticle, Story, StoryRevision, StoryTag, Tag


@override_settings(
    DEBUG=False,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class StoryErrorPageTests(SimpleTestCase):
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

    def unavailable(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "stories/error_base.html")
        html = response.content.decode()
        self.assertIn("Error 404", html)
        self.assertIn('class="navigation-pill"', html)
        self.assertIn("stories/js/navigation.js", html)
        self.assertNotIn("Private headline", html)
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
