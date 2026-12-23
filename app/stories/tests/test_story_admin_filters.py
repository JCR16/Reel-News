from django.contrib.admin import AdminSite
from django.contrib.auth import get_user_model
from django.db import connections
from django.db.utils import ConnectionHandler
from django.test import RequestFactory, SimpleTestCase

from stories.admin import (
    CurrentRevisionGenerationModelFilter,
    CurrentRevisionReviewerFilter,
    CurrentRevisionStatusFilter,
    PublicationStateFilter,
    StoryAdmin,
    StoryCreatorFilter,
)
from stories.models import Story, StoryRevision


class StoryAttributionFilterTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Exercise real ORM joins for unmanaged tables in a disposable database.
        alias = "story_filters"
        db = ConnectionHandler({
            "default": {},
            alias: {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        })[alias]
        connections[alias] = db
        cls.addClassCleanup(connections.__delitem__, alias)
        cls.addClassCleanup(db.close)
        User = get_user_model()
        with db.schema_editor() as editor:
            for model in (User, Story, StoryRevision):
                editor.create_model(model)

        for pk, name in enumerate(["alice", "bob", "carol"], 1):
            User.objects.using(alias).create(pk=pk, username=name)
        cls.stories = Story.objects.using(alias).order_by("pk")
        cls.stories.create(pk=1, currentrevisionnum=3, publishedrevisionnum=2)
        cls.stories.create(pk=2, currentrevisionnum=1)
        cls.stories.create(pk=3, currentrevisionnum=1, publishedrevisionnum=1)
        cls.stories.create(pk=4, currentrevisionnum=1)
        for story, num, status, creator, model, reviewer in [
            (1, 1, "Rejected", 1, "original", 3),
            (1, 2, "Published", 3, "published", 1),
            (1, 3, "Rejected", 2, "latest", 2),
            (2, 1, "Draft", None, None, None),
            (3, 1, "Published", None, None, None),
            (4, 1, "Rejected", 1, "latest", 2),
        ]:
            StoryRevision.objects.using(alias).create(
                storyid_id=story, revisionnum=num, status=status,
                created_by_user_id=creator, generation_model=model,
                reviewed_by_user_id=reviewer,
            )

    def setUp(self):
        self.request = RequestFactory().get("/")
        self.admin = StoryAdmin(Story, AdminSite())
        self.admin.get_queryset = lambda request: self.stories.all()

    def sidebar(self, filter_class, value):
        self.assertIn(filter_class, self.admin.list_filter)
        params = {filter_class.parameter_name: [value]}
        return filter_class(self.request, params, Story, self.admin)

    def ids(self, *filters):
        stories = self.stories.all()
        for filter_class, value in filters:
            stories = self.sidebar(filter_class, value).queryset(self.request, stories)
        return list(stories.values_list("pk", flat=True))

    def test_choices_only_include_distinct_relevant_values(self):
        for filter_class, options in [
            (StoryCreatorFilter, [("1", "alice")]),
            (CurrentRevisionGenerationModelFilter, [("model:latest", "latest")]),
            (CurrentRevisionReviewerFilter, [("2", "bob")]),
        ]:
            choices = self.sidebar(filter_class, "unknown").lookup_choices
            self.assertEqual(choices[:len(options)], options)
            self.assertEqual(len(choices), 3 if filter_class == CurrentRevisionReviewerFilter else 2)

    def test_original_creator_and_current_attribution_only(self):
        self.assertEqual(self.ids((StoryCreatorFilter, "1")), [1, 4])
        self.assertEqual(self.ids((StoryCreatorFilter, "2")), [])
        self.assertEqual(self.ids((CurrentRevisionReviewerFilter, "1")), [])
        self.assertEqual(self.ids((CurrentRevisionGenerationModelFilter, "model:published")), [])

    def test_missing_attribution_and_unreviewed_drafts(self):
        self.assertEqual(self.ids((StoryCreatorFilter, "unknown")), [2, 3])
        self.assertEqual(self.ids((CurrentRevisionGenerationModelFilter, "unknown")), [2, 3])
        self.assertEqual(self.ids((CurrentRevisionReviewerFilter, "unknown")), [3])
        self.assertEqual(self.ids((CurrentRevisionReviewerFilter, "not_reviewed")), [2])

    def test_combined_filters_preserve_publication_and_current_status(self):
        filters = [
            (StoryCreatorFilter, "1"),
            (CurrentRevisionGenerationModelFilter, "model:latest"),
            (CurrentRevisionReviewerFilter, "2"),
            (PublicationStateFilter, "published"),
        ]
        self.assertEqual(self.ids(*filters, (CurrentRevisionStatusFilter, "Rejected")), [1])
        self.assertEqual(self.ids(*filters, (CurrentRevisionStatusFilter, "Published")), [])
