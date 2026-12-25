# Source Attribution
# Reel News team: Tests public story visibility, history, source display, and bookmark state.
# Test framework: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from datetime import datetime

from django.conf import settings
from django.test import SimpleTestCase, RequestFactory, override_settings
from unittest.mock import ANY, patch, MagicMock, NonCallableMagicMock, call
from django.contrib.auth.models import AnonymousUser
from django.contrib.auth import get_user_model
from django.db import OperationalError
from django.http import Http404
from django.template.loader import render_to_string
from django.urls import reverse, resolve
from django.utils.functional import SimpleLazyObject

from stories.models import Story, StoryRevision
from stories.views import _sort_saved, feed, story_detail, story_history

User = get_user_model()


class SavedSortTests(SimpleTestCase):
    def test_sort_orders_nulls_and_ties(self):
        early, late = datetime(2026, 1, 1), datetime(2026, 2, 1)
        rows = [
            dict(id=3, headline="apple", saved_date=late, revision_date=early, source_count=0),
            dict(id=2, headline="Banana", saved_date=early, revision_date=late, source_count=3),
            dict(id=1, headline="APPLE", saved_date=late, revision_date=early, source_count=0),
            dict(id=4, headline=None, saved_date=None, revision_date=None, source_count=1),
        ]
        for key, asc, desc in (
            ("saved", [2, 1, 3, 4], [1, 3, 2, 4]),
            ("updated", [1, 3, 2, 4], [2, 1, 3, 4]),
            ("headline", [1, 3, 2, 4], [2, 1, 3, 4]),
            ("sources", [1, 3, 4, 2], [2, 4, 1, 3]),
        ):
            for direction, expected in (("asc", asc), ("desc", desc)):
                with self.subTest(key=key, direction=direction):
                    _sort_saved(rows, {"sort": key, "direction": direction})
                    self.assertEqual([row["id"] for row in rows], expected)
        for params in ({}, {"sort": "private", "direction": "asc"}, {"sort": "sources", "direction": "bad"}):
            _sort_saved(rows, params)
            self.assertEqual([row["id"] for row in rows], [1, 3, 2, 4])

    def test_links_keep_saved_and_repeated_parameters(self):
        request = RequestFactory().get("/?filter=saved&sort=headline&tag=a&tag=b")
        html = render_to_string("stories/_saved_stories.html", {
            "sorting": _sort_saved([], request.GET), "stories": [{"id": 1}],
        }, request=request)
        self.assertIn("Headline <span>· A–Z</span>", html)
        self.assertIn("filter=saved&amp;sort=updated&amp;tag=a&amp;tag=b&amp;direction=desc", html)
        self.assertEqual(html.count('aria-current="true"'), 1)

    def test_saved_sort_requires_login(self):
        request = RequestFactory().get("/?filter=saved&sort=sources")
        request.user = AnonymousUser()
        self.assertEqual(feed(request).status_code, 302)



@override_settings(
    STORAGES={
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
)
class FeedViewTests(SimpleTestCase):

    section_name = "Story Feed Views"

    def setUp(self):
        self.factory = RequestFactory()

    @patch("stories.views.Story.objects.filter")
    def test_feed_database_unavailable(self, mock_story_filter):
        queryset = mock_story_filter.return_value.order_by.return_value
        queryset.__iter__.side_effect = OperationalError("Database unavailable")
        response = self.client.get(reverse("feed"))

        self.assertContains(
            response, "Unable to retrieve stories. Try again later.", status_code=503
        )
        self.assertNotContains(response, "No stories available", status_code=503)

    def test_feed_session_database_unavailable(self):
        request = self.factory.get("/")
        load_user = MagicMock(side_effect=OperationalError("Database unavailable"))
        request.user = SimpleLazyObject(load_user)

        response = feed(request)

        self.assertContains(
            response, "Unable to retrieve stories. Try again later.", status_code=503
        )
        load_user.assert_called_once_with()

    @patch("stories.views.render")
    @patch("stories.views.Story.objects.filter")
    def test_feed_empty(self, mock_story_filter, mock_render):
        """Render an empty feed when no published stories exist"""

        mock_story_filter.return_value.order_by.return_value = []

        request = self.factory.get("/")
        request.user = AnonymousUser()

        response = feed(request)

        # Verify that only eligible published stories are requested.
        mock_story_filter.assert_called_once_with(
            status="Published",
            publishedrevisionnum__isnull=False,
        )

        mock_story_filter.return_value.order_by.assert_called_once_with(
            "storyid"
        )

        mock_render.assert_called_once_with(
            request,
            "stories/feed.html",
            {"stories": []},
        )

        self.assertIs(response, mock_render.return_value)

    @patch("stories.views.render")
    @patch("stories.views.StoryRevision.objects.filter")
    @patch("stories.views.Story.objects.filter")
    def test_feed_with_one_story(
        self,
        mock_story_filter,
        mock_revision_filter,
        mock_render,
    ):
        """Render a published story with its published content"""

        story = MagicMock(spec=Story)
        story.storyid = 1
        story.currentrevisionnum = 1
        story.publishedrevisionnum = 1
        story.status = "Published"
        story.imageurl = "https://example.com/image.jpg"

        revision = MagicMock(spec=StoryRevision)
        revision.headline = "Test Headline"
        revision.summary = "This is a test summary."
        revision.source_count = 3
        revision.datecreated = None
        revision.is_updated = False

        # Simulate database query results.
        mock_story_filter.return_value.order_by.return_value = [
            story
        ]

        mock_revision_filter.return_value.annotate.return_value.first.return_value = (
            revision
        )

        request = self.factory.get("/")
        request.user = AnonymousUser()

        response = feed(request)

        mock_story_filter.assert_called_once_with(
            status="Published",
            publishedrevisionnum__isnull=False,
        )

        # Verify that the published revision was requested.
        mock_revision_filter.assert_called_once_with(
            storyid_id=1,
            revisionnum=1,
            status="Published",
        )

        mock_render.assert_called_once_with(
            request,
            "stories/feed.html",
            {
                "stories": [
                    {
                        "id": 1,
                        "headline": "Test Headline",
                        "summary": "This is a test summary.",
                        "image": "https://example.com/image.jpg",
                        "source_count": 3,
                        "revision_date": None,
                        "is_updated": False,
                        "bookmarked": False,
                        "can_bookmark": False,
                    }
                ]
            },
        )

        self.assertIs(response, mock_render.return_value)



class ExpandedFeedViewTests(SimpleTestCase):
    """Expanded Story Feed Views"""

    def start_patch(self, target):
        # Automatically remove patches after each test.
        patcher = patch(f"stories.views.{target}")
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def setUp(self):
        self.factory = RequestFactory()

        self.user = MagicMock(spec=User)
        self.user.pk = 1
        self.user.is_authenticated = True

        self.anonymous_user = AnonymousUser()

        # Mock the published story query and its ordering.
        self.mock_story_filter = self.start_patch(
            "Story.objects.filter"
        )

        self.mock_order_by = (
            self.mock_story_filter.return_value.order_by
        )

        self.mock_filter = self.start_patch(
            "StoryRevision.objects.filter"
        )

        self.mock_get_bookmarks = self.start_patch(
            "get_bookmarks"
        )

        self.mock_tag_filter = self.start_patch("Tag.objects.filter")
        self.mock_tag_filter.return_value.values_list.return_value = []

        self.mock_render = self.start_patch("render")

        # Default to an empty feed and no bookmarks.
        self.mock_order_by.return_value = []

        self.mock_get_bookmarks.return_value.values_list.return_value = []

    # ---------------------------------------------------------
    # Test Helpers
    # ---------------------------------------------------------

    def create_request(self, authenticated=False):
        request = self.factory.get("/")

        request.user = (
            self.user
            if authenticated
            else self.anonymous_user
        )

        return request

    def create_story(
        self,
        story_id,
        status="Published",
        current_revision=1,
        published_revision=1,
        image=None,
    ):
        story = MagicMock(spec=Story)

        story.storyid = story_id
        story.status = status
        story.currentrevisionnum = current_revision
        story.publishedrevisionnum = published_revision
        story.imageurl = image

        return story

    def create_revision(self, headline, summary):
        revision = MagicMock(spec=StoryRevision)

        revision.headline = headline
        revision.summary = summary
        revision.source_count = 0
        revision.datecreated = None
        revision.is_updated = False

        return revision

    def configure_feed(self, stories, revisions):
        # Simulate the stories returned by the filtered query.
        self.mock_order_by.return_value = stories

        # Create a separate queryset for each revision lookup.
        querysets = []

        for revision in revisions:
            queryset = MagicMock()
            queryset.annotate.return_value.first.return_value = revision
            querysets.append(queryset)

        self.mock_filter.side_effect = querysets

    def get_rendered_stories(self):
        context = self.mock_render.call_args.args[2]
        return context["stories"]

    def test_saved_sort_uses_only_bookmarked_published_revisions(self):
        request = self.factory.get("/?filter=saved&sort=sources&direction=desc")
        request.user = self.user
        stories = [self.create_story(10), self.create_story(20, status="Archived"), self.create_story(30)]
        self.mock_get_bookmarks.return_value = [MagicMock(storyid=s, datecreated=None) for s in stories]
        popular = self.create_revision("Archived", "Summary")
        popular.source_count = 3
        self.configure_feed([], [self.create_revision("Current", "Summary"), popular, None])
        feed(request)
        self.assertEqual([item["id"] for item in self.get_rendered_stories()], [20, 10])
        for story in stories:
            self.mock_filter.assert_any_call(storyid_id=story.storyid,
                                             revisionnum=story.publishedrevisionnum, status="Published")

    def test_saved_feed_uses_the_users_bookmarks_in_bookmark_order(self):
        request = self.factory.get("/?filter=saved")
        request.user = self.user
        newest = self.create_story(20, status="Archived")
        oldest = self.create_story(10)
        newest_saved = datetime(2026, 12, 5)
        oldest_saved = datetime(2026, 12, 2)
        self.mock_get_bookmarks.return_value = [
            MagicMock(storyid=newest, datecreated=newest_saved),
            MagicMock(storyid=oldest, datecreated=oldest_saved),
        ]
        self.configure_feed([], [
            self.create_revision("Newest bookmark", "Summary"),
            self.create_revision("Older bookmark", "Summary"),
        ])

        feed(request)

        self.mock_get_bookmarks.assert_called_once_with(self.user)
        self.mock_story_filter.assert_not_called()
        self.assertTrue(self.mock_render.call_args.args[2]["saved_only"])
        stories = self.get_rendered_stories()
        self.assertEqual([story["id"] for story in stories], [20, 10])
        self.assertEqual([story["saved_date"] for story in stories], [newest_saved, oldest_saved])
        self.assertTrue(all(story["bookmarked"] for story in stories))

    def test_saved_filter_choices_are_grouped_and_alphabetized(self):
        request = self.factory.get("/?filter=saved")
        request.user = self.user
        story = self.create_story(1)
        self.mock_get_bookmarks.return_value = [MagicMock(storyid=story, datecreated=None)]
        self.configure_feed([], [self.create_revision("Story", "Summary")])
        self.mock_tag_filter.return_value.values_list.return_value = [
            (5, "world", "topic"),
            (3, "Technology", "topic"),
            (8, "Beta", "tag"),
            (9, " alpha ", "tag"),
            (7, "   ", "topic"),
        ]

        feed(request)

        self.mock_tag_filter.assert_called_once_with(type__in=("topic", "tag"))
        choices = self.mock_render.call_args.args[2]["filter_choices"]
        self.assertEqual([(item["id"], item["name"]) for item in choices["topic"]],
                         [(3, "Technology"), (5, "world")])
        self.assertEqual([(item["id"], item["name"]) for item in choices["tag"]],
                         [(9, "alpha"), (8, "Beta")])

    # ---------------------------------------------------------
    # Publication Visibility Tests
    # ---------------------------------------------------------

    def test_feed_filters_published_stories(self):
        """Request only published stories with a published revision"""

        feed(self.create_request())

        # Verify the publication restrictions applied to the query.
        self.mock_story_filter.assert_called_once_with(
            status="Published",
            publishedrevisionnum__isnull=False,
        )

        self.mock_order_by.assert_called_once_with("storyid")

    def test_feed_uses_published_revision(self):
        """Display the published revision instead of the working revision"""

        for current_revision, published_revision in (
            (2, 1),
            (5, 3),
            (10, 7),
        ):
            with self.subTest(
                current_revision=current_revision,
                published_revision=published_revision,
            ):
                self.mock_filter.reset_mock()
                self.mock_render.reset_mock()

                story = self.create_story(
                    story_id=10,
                    current_revision=current_revision,
                    published_revision=published_revision,
                )

                revision = self.create_revision(
                    "Published headline",
                    "Published summary.",
                )

                self.configure_feed([story], [revision])

                feed(self.create_request())

                # The working revision must never be requested.
                self.mock_filter.assert_called_once_with(
                    storyid_id=10,
                    revisionnum=published_revision,
                    status="Published",
                )

                results = self.get_rendered_stories()

                self.assertEqual(len(results), 1)

                self.assertEqual(
                    results[0]["headline"],
                    "Published headline",
                )

                self.assertEqual(
                    results[0]["summary"],
                    "Published summary.",
                )

    def test_feed_requires_published_revision_status(self):
        """Require the referenced revision to have Published status"""

        story = self.create_story(
            story_id=10,
            current_revision=2,
            published_revision=1,
        )

        # Simulate a revision lookup returning no matching
        # published revision.
        self.configure_feed([story], [None])

        feed(self.create_request())

        self.mock_filter.assert_called_once_with(
            storyid_id=10,
            revisionnum=1,
            status="Published",
        )

        self.assertEqual(self.get_rendered_stories(), [])

    def test_feed_omits_story_status(self):
        """Do not pass the redundant story status to the template"""

        story = self.create_story(10)

        revision = self.create_revision(
            "Test headline",
            "Test summary.",
        )

        self.configure_feed([story], [revision])

        feed(self.create_request())

        results = self.get_rendered_stories()

        self.assertEqual(len(results), 1)
        self.assertNotIn("status", results[0])

    # ---------------------------------------------------------
    # Feed Content Tests
    # ---------------------------------------------------------

    def test_feed_multiple_stories(self):
        """Render multiple stories with their corresponding content"""

        stories = [
            self.create_story(
                story_id=10,
                image="https://example.com/first.jpg",
            ),
            self.create_story(
                story_id=20,
                image="https://example.com/second.jpg",
            ),
        ]

        revisions = [
            self.create_revision(
                "First headline",
                "First summary.",
            ),
            self.create_revision(
                "Second headline",
                "Second summary.",
            ),
        ]

        self.configure_feed(stories, revisions)

        request = self.create_request()
        response = feed(request)

        self.assertEqual(
            self.mock_filter.call_args_list,
            [
                call(
                    storyid_id=10,
                    revisionnum=1,
                    status="Published",
                ),
                call(
                    storyid_id=20,
                    revisionnum=1,
                    status="Published",
                ),
            ],
        )

        self.mock_render.assert_called_once_with(
            request,
            "stories/feed.html",
            {
                "stories": [
                    {
                        "id": 10,
                        "headline": "First headline",
                        "summary": "First summary.",
                        "image": "https://example.com/first.jpg",
                        "source_count": 0,
                        "revision_date": None,
                        "is_updated": False,
                        "bookmarked": False,
                        "can_bookmark": False,
                    },
                    {
                        "id": 20,
                        "headline": "Second headline",
                        "summary": "Second summary.",
                        "image": "https://example.com/second.jpg",
                        "source_count": 0,
                        "revision_date": None,
                        "is_updated": False,
                        "bookmarked": False,
                        "can_bookmark": False,
                    },
                ],
            },
        )

        self.assertIs(response, self.mock_render.return_value)

    def test_feed_story_ordering(self):
        """Preserve the story ordering returned by the database"""

        stories = [
            self.create_story(10),
            self.create_story(20),
            self.create_story(30),
        ]

        revisions = [
            self.create_revision("First", "First summary."),
            self.create_revision("Second", "Second summary."),
            self.create_revision("Third", "Third summary."),
        ]

        self.configure_feed(stories, revisions)

        feed(self.create_request())

        self.mock_order_by.assert_called_once_with("storyid")

        results = self.get_rendered_stories()

        self.assertEqual(
            [story["id"] for story in results],
            [10, 20, 30],
        )

    def test_feed_skip_missing_revision(self):
        """Skip a story whose published revision does not exist"""

        stories = [
            self.create_story(10),
            self.create_story(20),
            self.create_story(30),
        ]

        revisions = [
            self.create_revision("First", "First summary."),
            None,
            self.create_revision("Third", "Third summary."),
        ]

        self.configure_feed(stories, revisions)

        feed(self.create_request())

        results = self.get_rendered_stories()

        # A missing revision should not prevent other
        # published stories from being displayed.
        self.assertEqual(
            [story["id"] for story in results],
            [10, 30],
        )

        self.assertEqual(self.mock_filter.call_count, 3)

    def test_feed_all_revisions_missing(self):
        """Return an empty feed when no published revisions exist"""

        stories = [
            self.create_story(10),
            self.create_story(20),
        ]

        self.configure_feed(stories, [None, None])

        request = self.create_request()

        feed(request)

        self.mock_render.assert_called_once_with(
            request,
            "stories/feed.html",
            {"stories": []},
        )

        self.assertEqual(self.mock_filter.call_count, 2)

    def test_feed_orders_published_revisions_newest_first(self):
        stories = [self.create_story(story_id) for story_id in (10, 20, 30)]
        revisions = [self.create_revision("Headline", "Summary.") for _ in stories]
        revisions[1].datecreated = datetime(2026, 12, 1)
        revisions[2].datecreated = datetime(2026, 12, 5)
        self.configure_feed(stories, revisions)

        feed(self.create_request())

        self.assertEqual(
            [story["id"] for story in self.get_rendered_stories()],
            [30, 20, 10],
        )

    def test_feed_story_without_image(self):
        """Render a story without an associated image"""

        story = self.create_story(
            story_id=10,
            image=None,
        )

        revision = self.create_revision(
            "Test headline",
            "Test summary.",
        )

        self.configure_feed([story], [revision])

        feed(self.create_request())

        results = self.get_rendered_stories()

        self.assertEqual(len(results), 1)
        self.assertIsNone(results[0]["image"])

    # ---------------------------------------------------------
    # Bookmark Tests
    # ---------------------------------------------------------

    def test_feed_anonymous_bookmark_behavior(self):
        """Disable bookmark controls for anonymous visitors"""

        story = self.create_story(10)

        revision = self.create_revision(
            "Test headline",
            "Test summary.",
        )

        self.configure_feed([story], [revision])

        feed(self.create_request())

        self.mock_get_bookmarks.assert_not_called()

        results = self.get_rendered_stories()

        self.assertIs(results[0]["bookmarked"], False)
        self.assertIs(results[0]["can_bookmark"], False)

    def test_feed_authenticated_bookmarked_story(self):
        """Identify an authenticated user's bookmarked story"""

        story = self.create_story(10)

        revision = self.create_revision(
            "Test headline",
            "Test summary.",
        )

        self.configure_feed([story], [revision])

        self.mock_get_bookmarks.return_value.values_list.return_value = [
            10
        ]

        feed(self.create_request(authenticated=True))

        self.mock_get_bookmarks.assert_called_once_with(
            self.user
        )

        self.mock_get_bookmarks.return_value.values_list.assert_called_once_with(
            "storyid_id",
            flat=True,
        )

        results = self.get_rendered_stories()

        self.assertIs(results[0]["bookmarked"], True)
        self.assertIs(results[0]["can_bookmark"], True)

    def test_feed_authenticated_unbookmarked_story(self):
        """Identify a story the authenticated user has not bookmarked"""

        story = self.create_story(10)

        revision = self.create_revision(
            "Test headline",
            "Test summary.",
        )

        self.configure_feed([story], [revision])

        self.mock_get_bookmarks.return_value.values_list.return_value = []

        feed(self.create_request(authenticated=True))

        results = self.get_rendered_stories()

        self.assertIs(results[0]["bookmarked"], False)
        self.assertIs(results[0]["can_bookmark"], True)

    def test_feed_multiple_bookmark_states(self):
        """Assign independent bookmark states to multiple stories"""

        stories = [
            self.create_story(10),
            self.create_story(20),
            self.create_story(30),
        ]

        revisions = [
            self.create_revision("First", "First summary."),
            self.create_revision("Second", "Second summary."),
            self.create_revision("Third", "Third summary."),
        ]

        self.configure_feed(stories, revisions)

        # Include a bookmarked story that is absent from the feed.
        self.mock_get_bookmarks.return_value.values_list.return_value = [
            10, 30, 999
        ]

        feed(self.create_request(authenticated=True))

        results = self.get_rendered_stories()

        self.assertEqual(
            [story["bookmarked"] for story in results],
            [True, False, True],
        )

        self.assertEqual(
            [story["can_bookmark"] for story in results],
            [True, True, True],
        )

        # Retrieve bookmarks only once for the entire feed.
        self.mock_get_bookmarks.assert_called_once_with(
            self.user
        )

        self.mock_get_bookmarks.return_value.values_list.assert_called_once_with(
            "storyid_id",
            flat=True,
        )

    def test_feed_authenticated_empty_feed(self):
        """Handle an authenticated user viewing an empty feed"""

        self.mock_order_by.return_value = []

        request = self.create_request(authenticated=True)

        feed(request)

        self.mock_get_bookmarks.assert_called_once_with(
            self.user
        )

        self.mock_filter.assert_not_called()

        self.mock_render.assert_called_once_with(
            request,
            "stories/feed.html",
            {"stories": []},
        )



@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class StoryDetailViewTests(SimpleTestCase):
    """Story Detail Views"""

    def start_patch(self, target):
        # Automatically remove patches after each test.
        patcher = patch(f"stories.views.{target}")
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def setUp(self):
        self.factory = RequestFactory()

        # Create a mock authenticated user.
        self.user = MagicMock(spec=User)
        self.user.pk = 1
        self.user.is_authenticated = True

        # Mock the bookmark lookup to avoid database access.
        self.mock_is_bookmarked = self.start_patch("is_bookmarked")
        self.mock_is_bookmarked.return_value = False

        # Create a mock published story.
        self.story = NonCallableMagicMock(spec=Story)
        self.story.storyid = 10
        self.story.status = "Published"
        self.story.currentrevisionnum = 1
        self.story.publishedrevisionnum = 1

        self.story.tag_links.values_list.return_value = []

        # Create the corresponding published revision.
        self.revision = NonCallableMagicMock(spec=StoryRevision)
        self.revision.revisionnum = 1
        self.revision.status = "Published"
        self.revision.headline = "Test headline"
        self.revision.summary = "Test summary."

        # Mock story and revision retrieval.
        self.mock_get_object = self.start_patch(
            "get_object_or_404"
        )

        self.mock_get_object.side_effect = [
            self.story,
            self.revision,
        ]

        # Mock the public version number calculation.
        self.mock_revision_filter = self.start_patch(
            "StoryRevision.objects.filter"
        )

        self.mock_revision_filter.return_value.count.return_value = 1

        # Mock source article retrieval.
        self.mock_source_filter = self.start_patch(
            "RevisionArticle.objects.filter"
        )

        self.mock_select_related = (
            self.mock_source_filter.return_value.select_related
        )

        self.mock_order_by = (
            self.mock_select_related.return_value.alias.return_value.annotate.return_value.order_by
        )

        # Default to no source articles.
        self.mock_order_by.return_value = []

        self.mock_render = self.start_patch("render")

    # ---------------------------------------------------------
    # Test Helpers
    # ---------------------------------------------------------

    def create_request(self, story_id=10, authenticated=False):
        """Construct a request to the story detail endpoint."""

        url = reverse(
            "story_detail",
            kwargs={"story_id": story_id},
        )

        request = self.factory.get(url)
        request.user = self.user if authenticated else AnonymousUser()

        return request

    def assert_story_lookup(self, story_id=10):
        """Verify the public story eligibility requirements."""

        self.mock_get_object.assert_any_call(
            Story,
            storyid=story_id,
            status__in=("Published", "Archived"),
            publishedrevisionnum__isnull=False,
        )

    def assert_revision_lookup(self, revision_num=1):
        """Verify the published revision lookup."""

        self.mock_get_object.assert_any_call(
            StoryRevision,
            storyid_id=10,
            revisionnum=revision_num,
            status="Published",
        )

    def create_source(
        self,
        title,
        url,
        publisher_name=None,
        bias_category=None,
    ):
        """Create a mock source article and its publisher."""

        source = MagicMock()

        source.articleid.title = title
        source.articleid.link = url

        if publisher_name is not None:
            publisher = MagicMock()
            publisher.name = publisher_name
            publisher.biascategory = bias_category

            source.articleid.publisherid = publisher
        else:
            source.articleid.publisherid = None

        return source

    # ---------------------------------------------------------
    # Story Detail Rendering Tests
    # ---------------------------------------------------------

    def render_detail_with_tags(self, names, revision_num=None, tags=()):
        self.story.imageurl = None
        self.story.tag_links.values_list.return_value = [("topic", name) for name in names] + [("tag", name) for name in tags]
        self.revision.datecreated = None
        story_detail(self.create_request(), story_id=10, revision_num=revision_num)
        self.story.tag_links.values_list.assert_called_once_with("tagid__type", "tagid__name")
        _, template, context = self.mock_render.call_args.args
        return render_to_string(template, context)

    def test_archive_and_previous_version_notices_are_independent(self):
        self.story.currentrevisionnum = 2
        self.story.publishedrevisionnum = self.revision.revisionnum = 2
        older = StoryRevision(revisionnum=1, status="Published", headline="Earlier version")
        latest_url = reverse("story_detail", args=[self.story.storyid])
        for status in ("Published", "Archived"):
            for revision_num in (None, 1):
                with self.subTest(status=status, revision_num=revision_num):
                    self.story.status = status
                    self.story.tag_links.values_list.reset_mock()
                    self.mock_get_object.side_effect = [self.story, self.revision, older]
                    html = self.render_detail_with_tags([], revision_num=revision_num)
                    before_headline = html.split("<h1>")[0]
                    if status == "Archived":
                        self.assertIn("Archived story", before_headline)
                        self.assertIn("This story has been archived and may no longer receive updates. "
                                      "Its published content and sources remain available.", before_headline)
                    else:
                        self.assertNotIn("Archived story", html)
                    if revision_num is None:
                        self.assertNotIn("Viewing a previous version", html)
                        self.assertNotIn("View Latest Version", html)
                    else:
                        self.assertIn("Viewing a previous version", before_headline)
                        self.assertInHTML(f'<a href="{latest_url}">View Latest Version &rarr;</a>', before_headline)
                        if status == "Archived":
                            self.assertLess(html.index("Archived story"), html.index("Viewing a previous version"))

    def test_topic_and_tag_sections(self):
        html = self.render_detail_with_tags(["Technology"], tags=["Nvidia", " AI ", " "])
        self.assertInHTML('<ul class="story-tags" id="story-tags" aria-label="Story tags"><li>AI</li><li>Nvidia</li></ul>', html)
        self.assertNotIn("tag-toggle-item", html)
        self.assertLess(html.index("story-topics"), html.index("story-tags"))
        self.assertLess(html.index("story-tags"), html.index("story-actions"))

    def test_tags_without_topics(self):
        html = self.render_detail_with_tags([], tags=["Nvidia"])
        self.assertNotIn("story-topics", html)
        self.assertIn("story-tags", html)

    def test_topics_are_sorted_trimmed_and_noninteractive(self):
        html = self.render_detail_with_tags(["World", "", " arts & culture ", None, "Health", "  "])
        self.assertInHTML(
            '<ul class="story-topics" aria-label="Story topics">'
            '<li>arts &amp; culture</li><li>Health</li><li>World</li></ul>',
            html,
        )
        self.assertLess(html.index('class="story-meta"'), html.index('class="story-topics"'))
        self.assertLess(html.index('class="story-topics"'), html.index('class="story-actions"'))

    def test_no_topics_row_without_named_tags(self):
        for names in ([], [None, "", " \t "]):
            with self.subTest(names=names):
                self.mock_get_object.side_effect = [self.story, self.revision]
                self.story.tag_links.values_list.reset_mock()
                self.assertNotIn('class="story-topics"', self.render_detail_with_tags(names))

    def test_historical_version_displays_story_topics(self):
        self.story.currentrevisionnum = 4
        self.story.publishedrevisionnum = self.revision.revisionnum = 3
        older = StoryRevision(revisionnum=1, status="Published", headline="Earlier version")
        self.mock_get_object.side_effect = [self.story, self.revision, older]
        html = self.render_detail_with_tags(["World", "Health"], revision_num=1)
        self.assert_revision_lookup(revision_num=1)
        self.assertIn("Viewing a previous version", html)
        self.assertInHTML(
            '<ul class="story-topics" aria-label="Story topics"><li>Health</li><li>World</li></ul>',
            html,
        )

    def test_story_detail_success(self):
        """Render a published story and its published revision"""

        request = self.create_request()

        response = story_detail(request, story_id=10)

        self.assert_story_lookup()
        self.assert_revision_lookup()

        self.assertEqual(self.mock_get_object.call_count, 2)

        self.mock_render.assert_called_once_with(
            request,
            "stories/detail.html",
            {
                "story": self.story,
                "revision": self.revision,
                "sources": [],
                "topics": [],
                "tags": [],
                "is_historical": False,
                "version_num": 1,
                "latest_version_num": 1,
                "can_bookmark": False,
                "bookmarked": False,
            },
        )

        self.assertIs(
            response,
            self.mock_render.return_value,
        )

    def test_story_detail_archived_story(self):
        """Allow direct access to an archived story"""

        self.story.status = "Archived"

        request = self.create_request()

        response = story_detail(request, story_id=10)

        self.assert_story_lookup()
        self.assert_revision_lookup()

        self.mock_render.assert_called_once_with(
            request,
            "stories/detail.html",
            {
                "story": self.story,
                "revision": self.revision,
                "sources": [],
                "topics": [],
                "tags": [],
                "is_historical": False,
                "version_num": 1,
                "latest_version_num": 1,
                "can_bookmark": False,
                "bookmarked": False,
            },
        )

        self.assertIs(
            response,
            self.mock_render.return_value,
        )

    # ---------------------------------------------------------
    # Publication Visibility Tests
    # ---------------------------------------------------------

    def test_story_detail_public_access_requirements(self):
        """Require an eligible story status and published revision"""

        story_detail(
            self.create_request(),
            story_id=10,
        )

        # Verify that the story eligibility restrictions are
        # applied before retrieving the revision.
        self.assertEqual(
            self.mock_get_object.call_args_list[0],
            call(
                Story,
                storyid=10,
                status__in=("Published", "Archived"),
                publishedrevisionnum__isnull=False,
            ),
        )

    def test_story_detail_uses_published_revision(self):
        """Display published content instead of the working revision"""

        for current_revision, published_revision in (
            (2, 1),
            (5, 3),
            (10, 7),
        ):
            with self.subTest(
                current_revision=current_revision,
                published_revision=published_revision,
            ):
                self.mock_get_object.reset_mock()
                self.mock_source_filter.reset_mock()
                self.mock_render.reset_mock()

                self.story.currentrevisionnum = current_revision
                self.story.publishedrevisionnum = published_revision

                self.revision.revisionnum = published_revision

                self.mock_get_object.side_effect = [
                    self.story,
                    self.revision,
                ]

                request = self.create_request()

                story_detail(request, story_id=10)

                # Verify that the working revision is never requested.
                self.assertEqual(
                    self.mock_get_object.call_args_list,
                    [
                        call(
                            Story,
                            storyid=10,
                            status__in=("Published", "Archived"),
                            publishedrevisionnum__isnull=False,
                        ),
                        call(
                            StoryRevision,
                            storyid_id=10,
                            revisionnum=published_revision,
                            status="Published",
                        ),
                    ],
                )

                # Sources must also belong to the published revision.
                self.mock_source_filter.assert_called_once_with(
                    storyid_id=10,
                    revisionnum=published_revision,
                )

                self.mock_render.assert_called_once_with(
                    request,
                    "stories/detail.html",
                    {
                        "story": self.story,
                        "revision": self.revision,
                        "sources": [],
                        "topics": [],
                        "tags": [],
                        "is_historical": False,
                        "version_num": 1,
                        "latest_version_num": 1,
                        "can_bookmark": False,
                        "bookmarked": False,
                    },
                )

    def test_story_detail_requires_published_revision_status(self):
        """Require the referenced revision to have Published status"""

        # Simulate a published pointer that does not reference
        # a revision matching the publication requirements.
        self.mock_get_object.side_effect = [
            self.story,
            Http404("Published revision not found."),
        ]

        with self.assertRaises(Http404):
            story_detail(
                self.create_request(),
                story_id=10,
            )

        self.assert_revision_lookup()

        self.mock_source_filter.assert_not_called()
        self.mock_render.assert_not_called()

    # ---------------------------------------------------------
    # Source Article Tests
    # ---------------------------------------------------------

    def test_story_detail_source_query(self):
        """Retrieve sources associated with the published revision"""

        story_detail(
            self.create_request(),
            story_id=10,
        )

        self.mock_source_filter.assert_called_once_with(
            storyid_id=10,
            revisionnum=1,
        )

        # Retrieve article and publisher information together.
        self.mock_select_related.assert_called_once_with(
            "articleid",
            "articleid__publisherid",
        )

        # Preserve deterministic source ordering.
        self.mock_order_by.assert_called_once_with(
            ANY, "articleid_id"
        )

    def test_story_detail_multiple_sources(self):
        """Pass multiple source articles to the detail template"""

        sources = [
            self.create_source(
                "First article",
                "https://example.com/first",
                "First Publisher",
                "Left",
            ),
            self.create_source(
                "Second article",
                "https://example.com/second",
                "Second Publisher",
                "Center",
            ),
            self.create_source(
                "Third article",
                "https://example.com/third",
                "Third Publisher",
                "Right",
            ),
        ]

        self.mock_order_by.return_value = sources

        request = self.create_request()

        story_detail(request, story_id=10)

        self.mock_render.assert_called_once_with(
            request,
            "stories/detail.html",
            {
                "story": self.story,
                "revision": self.revision,
                "sources": sources,
                "topics": [],
                "tags": [],
                "is_historical": False,
                "version_num": 1,
                "latest_version_num": 1,
                "can_bookmark": False,
                "bookmarked": False,
            },
        )

    def test_story_detail_no_sources(self):
        """Render the detail page when no source articles exist"""

        self.mock_order_by.return_value = []

        request = self.create_request()

        response = story_detail(request, story_id=10)

        context = self.mock_render.call_args.args[2]

        self.assertEqual(context["sources"], [])
        self.assertIs(response, self.mock_render.return_value)

    def test_story_detail_source_without_publisher(self):
        """Pass through source articles without publisher information"""

        source = self.create_source(
            "Article without publisher",
            "https://example.com/article",
        )

        self.mock_order_by.return_value = [source]

        story_detail(
            self.create_request(),
            story_id=10,
        )

        context = self.mock_render.call_args.args[2]

        self.assertEqual(context["sources"], [source])

        self.assertIsNone(
            context["sources"][0].articleid.publisherid
        )

    # ---------------------------------------------------------
    # Missing Object and Access Failure Tests
    # ---------------------------------------------------------

    def test_story_detail_nonexistent_story(self):
        """Raise HTTP 404 when the requested story does not exist"""

        self.mock_get_object.side_effect = Http404(
            "Story not found."
        )

        request = self.create_request(story_id=999)

        with self.assertRaises(Http404):
            story_detail(request, story_id=999)

        self.mock_get_object.assert_called_once_with(
            Story,
            storyid=999,
            status__in=("Published", "Archived"),
            publishedrevisionnum__isnull=False,
        )

        # Do not retrieve revisions or sources for a missing story.
        self.mock_source_filter.assert_not_called()
        self.mock_render.assert_not_called()

    def test_story_detail_missing_revision(self):
        """Raise HTTP 404 when the published revision does not exist"""

        self.mock_get_object.side_effect = [
            self.story,
            Http404("Revision not found."),
        ]

        with self.assertRaises(Http404):
            story_detail(
                self.create_request(),
                story_id=10,
            )

        self.assert_story_lookup()
        self.assert_revision_lookup()

        self.assertEqual(self.mock_get_object.call_count, 2)

        # A detail page cannot be rendered without a revision.
        self.mock_source_filter.assert_not_called()
        self.mock_render.assert_not_called()



    # ---------------------------------------------------------
    # Historical Revision Tests
    # ---------------------------------------------------------

    def test_story_detail_historical_revision(self):
        """Display a historical revision and its associated sources"""

        # The latest published revision is revision 7.
        self.story.currentrevisionnum = 8
        self.story.publishedrevisionnum = 7
        self.revision.revisionnum = 7

        # Create an older published revision.
        historical_revision = MagicMock(spec=StoryRevision)
        historical_revision.revisionnum = 4
        historical_revision.status = "Published"
        historical_revision.headline = "Historical headline"
        historical_revision.summary = "Historical summary."

        self.mock_get_object.side_effect = [
            self.story,
            self.revision,
            historical_revision,
        ]

        # Revision 4 represents the second published version.
        self.mock_revision_filter.return_value.count.side_effect = [2, 3]

        sources = [
            self.create_source(
                "Historical article",
                "https://example.com/historical",
                "Historical Publisher",
                "Center",
            ),
        ]

        self.mock_order_by.return_value = sources

        request = self.create_request()

        response = story_detail(
            request,
            story_id=10,
            revision_num=4,
        )

        # Verify both the latest and historical revision lookups.
        self.assert_story_lookup()
        self.assert_revision_lookup(revision_num=7)
        self.assert_revision_lookup(revision_num=4)

        self.assertEqual(self.mock_get_object.call_count, 3)

        # Sources must belong to the historical revision.
        self.mock_source_filter.assert_called_once_with(
            storyid_id=10,
            revisionnum=4,
        )

        self.mock_render.assert_called_once_with(
            request,
            "stories/detail.html",
            {
                "story": self.story,
                "revision": historical_revision,
                "sources": sources,
                "topics": [],
                "tags": [],
                "is_historical": True,
                "version_num": 2,
                "latest_version_num": 3,
                "can_bookmark": False,
                "bookmarked": False,
            },
        )

        self.assertIs(response, self.mock_render.return_value)

    def test_story_detail_explicit_latest_revision(self):
        """Treat an explicitly requested latest revision as current"""

        self.story.publishedrevisionnum = 5
        self.revision.revisionnum = 5

        self.mock_revision_filter.return_value.count.return_value = 3

        story_detail(
            self.create_request(),
            story_id=10,
            revision_num=5,
        )

        # The latest revision should not be retrieved twice.
        self.assertEqual(self.mock_get_object.call_count, 2)

        self.assert_revision_lookup(revision_num=5)

        context = self.mock_render.call_args.args[2]

        self.assertIs(context["revision"], self.revision)
        self.assertFalse(context["is_historical"])
        self.assertEqual(context["version_num"], 3)

    def test_story_detail_public_version_number(self):
        """Count only published revisions through the selected revision"""

        self.story.publishedrevisionnum = 7
        self.revision.revisionnum = 7

        # Simulate three published revisions among seven revisions.
        self.mock_revision_filter.return_value.count.return_value = 3

        story_detail(
            self.create_request(),
            story_id=10,
        )

        # Verify unpublished and later revisions are excluded.
        self.mock_revision_filter.assert_called_once_with(
            storyid_id=10,
            status="Published",
            revisionnum__lte=7,
        )

        self.mock_revision_filter.return_value.count.assert_called_once_with()

        context = self.mock_render.call_args.args[2]

        self.assertEqual(context["version_num"], 3)
        self.assertFalse(context["is_historical"])

    def test_story_detail_unavailable_historical_revision(self):
        """Reject historical revisions that are not publicly available"""

        self.story.publishedrevisionnum = 7
        self.revision.revisionnum = 7

        # Simulate revisions that fail the public lookup.
        for revision_num, reason in (
            (2, "Draft"),
            (4, "Rejected"),
            (999, "Nonexistent"),
        ):
            with self.subTest(reason=reason):
                self.mock_get_object.reset_mock()

                self.mock_get_object.side_effect = [
                    self.story,
                    self.revision,
                    Http404("Published revision not found."),
                ]

                with self.assertRaises(Http404):
                    story_detail(
                        self.create_request(),
                        story_id=10,
                        revision_num=revision_num,
                    )

                # The requested revision must have Published status.
                self.assert_revision_lookup(
                    revision_num=revision_num,
                )

                self.assertEqual(
                    self.mock_get_object.call_count,
                    3,
                )

                # Unavailable revisions must not expose any content.
                self.mock_revision_filter.assert_not_called()
                self.mock_source_filter.assert_not_called()
                self.mock_render.assert_not_called()

    def test_story_detail_historical_invalid_published_pointer(self):
        """Reject historical access when the published pointer is invalid"""

        self.story.publishedrevisionnum = 7

        self.mock_get_object.side_effect = [
            self.story,
            Http404("Published revision not found."),
        ]

        with self.assertRaises(Http404):
            story_detail(
                self.create_request(),
                story_id=10,
                revision_num=4,
            )

        # Historical retrieval must not occur if the latest
        # published revision cannot be verified.
        self.assert_revision_lookup(revision_num=7)

        self.assertEqual(self.mock_get_object.call_count, 2)

        self.mock_revision_filter.assert_not_called()
        self.mock_source_filter.assert_not_called()
        self.mock_render.assert_not_called()

    def test_story_detail_archived_historical_revision(self):
        """Allow historical revision access for archived stories"""

        self.story.status = "Archived"
        self.story.publishedrevisionnum = 5
        self.revision.revisionnum = 5

        historical_revision = MagicMock(spec=StoryRevision)
        historical_revision.revisionnum = 2
        historical_revision.status = "Published"

        self.mock_get_object.side_effect = [
            self.story,
            self.revision,
            historical_revision,
        ]

        story_detail(
            self.create_request(),
            story_id=10,
            revision_num=2,
        )

        self.assert_story_lookup()
        self.assert_revision_lookup(revision_num=5)
        self.assert_revision_lookup(revision_num=2)

        context = self.mock_render.call_args.args[2]

        self.assertIs(context["story"], self.story)
        self.assertIs(context["revision"], historical_revision)
        self.assertTrue(context["is_historical"])
        self.assertEqual(context["version_num"], 1)

    # ---------------------------------------------------------
    # Bookmark Tests
    # ---------------------------------------------------------

    def test_story_detail_bookmarked(self):
        """Display the bookmarked state for an authenticated user"""
        self.mock_is_bookmarked.return_value = True
        request = self.create_request(authenticated=True)

        story_detail(request, story_id=10)

        self.mock_is_bookmarked.assert_called_once_with(self.user, 10)
        context = self.mock_render.call_args.args[2]
        self.assertIs(context["can_bookmark"], True)
        self.assertIs(context["bookmarked"], True)

    def test_story_detail_not_bookmarked(self):
        """Allow authenticated users to bookmark an unbookmarked story"""
        request = self.create_request(authenticated=True)

        story_detail(request, story_id=10)

        self.mock_is_bookmarked.assert_called_once_with(self.user, 10)
        context = self.mock_render.call_args.args[2]
        self.assertIs(context["can_bookmark"], True)
        self.assertIs(context["bookmarked"], False)

    def test_story_detail_anonymous_bookmarks(self):
        """Hide bookmark controls and skip lookup for anonymous users"""
        story_detail(self.create_request(), story_id=10)

        self.mock_is_bookmarked.assert_not_called()
        context = self.mock_render.call_args.args[2]
        self.assertIs(context["can_bookmark"], False)
        self.assertIs(context["bookmarked"], False)

    def test_story_detail_historical_bookmark(self):
        """Use the story-level bookmark for a historical revision"""
        self.story.publishedrevisionnum = 7
        self.revision.revisionnum = 7
        historical_revision = MagicMock(spec=StoryRevision)
        historical_revision.revisionnum = 4
        historical_revision.status = "Published"

        self.mock_get_object.side_effect = [
            self.story,
            self.revision,
            historical_revision,
        ]
        self.mock_is_bookmarked.return_value = True

        story_detail(
            self.create_request(authenticated=True),
            story_id=10,
            revision_num=4,
        )

        # Bookmarks belong to the story, not an individual revision.
        self.mock_is_bookmarked.assert_called_once_with(self.user, 10)
        context = self.mock_render.call_args.args[2]
        self.assertIs(context["revision"], historical_revision)
        self.assertIs(context["is_historical"], True)
        self.assertIs(context["can_bookmark"], True)
        self.assertIs(context["bookmarked"], True)

    def test_story_detail_archived_bookmark(self):
        """Allow authenticated users to bookmark archived stories"""
        self.story.status = "Archived"
        self.mock_is_bookmarked.return_value = True

        story_detail(
            self.create_request(authenticated=True),
            story_id=10,
        )

        self.mock_is_bookmarked.assert_called_once_with(self.user, 10)
        context = self.mock_render.call_args.args[2]
        self.assertIs(context["can_bookmark"], True)
        self.assertIs(context["bookmarked"], True)

        

class StoryHistoryViewTests(SimpleTestCase):
    """Test public access to published story revision history."""

    def start_patch(self, target):
        """Start a patch and automatically clean it up after testing."""
        patcher = patch(f"stories.views.{target}")
        mocked = patcher.start()
        self.addCleanup(patcher.stop)
        return mocked

    def setUp(self):
        self.factory = RequestFactory()

        # Create a published story with a newer working revision.
        self.story = MagicMock(spec=Story)
        self.story.storyid = 10
        self.story.status = "Published"
        self.story.currentrevisionnum = 8
        self.story.publishedrevisionnum = 7

        # Simulate three published revisions with gaps between them.
        # The missing revision numbers represent unpublished revisions.
        self.revision_1 = self.create_revision(1)
        self.revision_4 = self.create_revision(4)
        self.revision_7 = self.create_revision(7)

        self.revisions = [
            self.revision_1,
            self.revision_4,
            self.revision_7,
        ]

        # Mock retrieval of the story and its published revision.
        self.mock_get_object = self.start_patch(
            "get_object_or_404"
        )

        self.mock_get_object.side_effect = [
            self.story,
            self.revision_7,
        ]

        # Mock retrieval of the published revision history.
        self.mock_revision_filter = self.start_patch(
            "StoryRevision.objects.filter"
        )

        self.mock_order_by = (
            self.mock_revision_filter.return_value.annotate.return_value.order_by
        )

        self.mock_order_by.return_value = self.revisions

        # Mock template rendering.
        self.mock_render = self.start_patch("render")

    def create_revision(self, revision_num):
        """Create a mock published story revision."""
        revision = MagicMock(spec=StoryRevision)
        revision.revisionnum = revision_num
        revision.status = "Published"
        revision.headline = f"Revision {revision_num} headline"
        revision.summary = f"Revision {revision_num} summary."

        return revision

    def create_request(self):
        """Create a request to the public story history page."""
        return self.factory.get(
            reverse("story_history", args=[10])
        )

    def assert_story_lookup(self):
        """Verify the public story visibility requirements."""
        self.mock_get_object.assert_any_call(
            Story,
            storyid=10,
            status__in=("Published", "Archived"),
            publishedrevisionnum__isnull=False,
        )

    def assert_published_revision_lookup(self):
        """Verify retrieval of the currently published revision."""
        self.mock_get_object.assert_any_call(
            StoryRevision,
            storyid_id=10,
            revisionnum=self.story.publishedrevisionnum,
            status="Published",
        )

    def test_story_history_success(self):
        """Render the published revision history successfully"""

        request = self.create_request()

        response = story_history(request, story_id=10)

        self.assert_story_lookup()
        self.assert_published_revision_lookup()

        self.assertEqual(self.mock_get_object.call_count, 2)

        self.mock_render.assert_called_once_with(
            request,
            "stories/history.html",
            {
                "story": self.story,
                "published_revision": self.revision_7,
                "revisions": [
                    self.revision_7,
                    self.revision_4,
                    self.revision_1,
                ],
            },
        )

        self.assertIs(response, self.mock_render.return_value)

    def test_story_history_published_revision_filter(self):
        """Retrieve only published revisions belonging to the story"""

        story_history(self.create_request(), story_id=10)

        self.mock_revision_filter.assert_called_once_with(
            storyid_id=10,
            status="Published",
        )

        # Revisions must initially be retrieved in ascending order
        # so public version numbers can be assigned correctly.
        self.mock_order_by.assert_called_once_with("revisionnum")

    def test_story_history_public_version_numbers(self):
        """Assign consecutive public version numbers without gaps"""

        story_history(self.create_request(), story_id=10)

        for revision, expected_version in (
            (self.revision_1, 1),
            (self.revision_4, 2),
            (self.revision_7, 3),
        ):
            with self.subTest(
                revision_num=revision.revisionnum
            ):
                self.assertEqual(
                    revision.version_num,
                    expected_version,
                )

        # Internal revision identifiers must remain unchanged.
        self.assertEqual(self.revision_1.revisionnum, 1)
        self.assertEqual(self.revision_4.revisionnum, 4)
        self.assertEqual(self.revision_7.revisionnum, 7)

    def test_story_history_newest_version_first(self):
        """Display published versions from newest to oldest"""

        story_history(self.create_request(), story_id=10)

        context = self.mock_render.call_args.args[2]
        revisions = context["revisions"]

        self.assertEqual(
            [revision.revisionnum for revision in revisions],
            [7, 4, 1],
        )

        self.assertEqual(
            [revision.version_num for revision in revisions],
            [3, 2, 1],
        )

        # The first displayed revision is the published version.
        self.assertEqual(
            revisions[0].revisionnum,
            self.story.publishedrevisionnum,
        )

    def test_story_history_single_published_version(self):
        """Support stories with only one published version"""

        # Earlier internal revisions may have been rejected.
        self.mock_order_by.return_value = [
            self.revision_7,
        ]

        story_history(self.create_request(), story_id=10)

        context = self.mock_render.call_args.args[2]
        revisions = context["revisions"]

        self.assertEqual(len(revisions), 1)
        self.assertIs(revisions[0], self.revision_7)

        # Internal revision 7 is the first public version.
        self.assertEqual(revisions[0].version_num, 1)
        self.assertEqual(revisions[0].revisionnum, 7)

    def test_story_history_archived_story(self):
        """Allow public access to archived story history"""

        self.story.status = "Archived"

        story_history(self.create_request(), story_id=10)

        self.assert_story_lookup()
        self.assert_published_revision_lookup()

        context = self.mock_render.call_args.args[2]

        self.assertIs(context["story"], self.story)
        self.assertEqual(len(context["revisions"]), 3)

    def test_story_history_public_visibility_requirements(self):
        """Require a publicly accessible story and published pointer"""

        story_history(self.create_request(), story_id=10)

        # Draft and Changes Needed stories are excluded.
        # Stories without a published revision are also excluded.
        self.assert_story_lookup()

        self.assert_published_revision_lookup()

    def test_story_history_unavailable_story(self):
        """Reject access when the public story lookup fails"""

        for reason in (
            "Nonexistent story",
            "Draft story",
            "Changes Needed story",
            "Missing published pointer",
        ):
            with self.subTest(reason=reason):
                self.mock_get_object.reset_mock()

                self.mock_get_object.side_effect = Http404(
                    "Public story not found."
                )

                with self.assertRaises(Http404):
                    story_history(
                        self.create_request(),
                        story_id=10,
                    )

                self.assert_story_lookup()

                self.assertEqual(
                    self.mock_get_object.call_count,
                    1,
                )

                # Do not retrieve or render private history.
                self.mock_revision_filter.assert_not_called()
                self.mock_render.assert_not_called()

    def test_story_history_invalid_published_revision(self):
        """Reject history access when the published pointer is invalid"""

        self.mock_get_object.side_effect = [
            self.story,
            Http404("Published revision not found."),
        ]

        with self.assertRaises(Http404):
            story_history(
                self.create_request(),
                story_id=10,
            )

        self.assert_story_lookup()
        self.assert_published_revision_lookup()

        self.assertEqual(self.mock_get_object.call_count, 2)

        self.mock_revision_filter.assert_not_called()
        self.mock_render.assert_not_called()

    def test_story_history_anonymous_access(self):
        """Allow unauthenticated users to view published history"""

        request = self.create_request()
        request.user = AnonymousUser()

        response = story_history(request, story_id=10)

        self.assertFalse(request.user.is_authenticated)

        self.mock_render.assert_called_once()

        self.assertIs(response, self.mock_render.return_value)



class StoryURLTests(SimpleTestCase):
    """Story View URL Routing"""

    def test_story_detail_url(self):
        """Resolve the story detail endpoint"""

        url = reverse(
            "story_detail",
            kwargs={"story_id": 10},
        )

        match = resolve(url)

        # Verify that the URL resolves to the correct view.
        self.assertIs(match.func, story_detail)

        self.assertEqual(
            match.url_name,
            "story_detail",
        )

        # Verify that the story ID is passed as an integer.
        self.assertEqual(
            match.kwargs,
            {"story_id": 10},
        )

    def test_feed_url(self):
        """Resolve the story feed endpoint"""

        url = reverse("feed")

        match = resolve(url)

        self.assertIs(match.func, feed)
        self.assertEqual(match.url_name, "feed")
        self.assertEqual(match.kwargs, {})


    def test_story_history_url_reverse(self):
        """Generate the correct story history URL"""

        url = reverse("story_history", args=[10])

        self.assertEqual(url, "/stories/10/history/")

    def test_story_history_url_resolve(self):
        """Resolve the history URL to the correct view"""

        match = resolve("/stories/10/history/")

        self.assertIs(match.func, story_history)
        self.assertEqual(match.url_name, "story_history")
        self.assertEqual(match.kwargs, {
            "story_id": 10,
        })

    def test_story_revision_url_reverse(self):
        """Generate the correct historical revision URL"""

        url = reverse("story_revision", args=[10, 4])

        self.assertEqual(url, "/stories/10/revision/4/")

    def test_story_revision_url_resolve(self):
        """Resolve the historical revision URL to the correct view"""

        match = resolve("/stories/10/revision/4/")

        self.assertIs(match.func, story_detail)
        self.assertEqual(match.url_name, "story_revision")
        self.assertEqual(match.kwargs, {
            "story_id": 10,
            "revision_num": 4,
        })
