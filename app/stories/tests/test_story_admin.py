# Source Attribution
# Reel News team: Tests editorial admin fields, revision displays, and action restrictions.
# Test framework: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import json

from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.admin import AdminSite, ModelAdmin
from django.test import SimpleTestCase, RequestFactory
from django.urls import reverse

from stories.admin import ArticleAdmin, StoryAdmin
from stories.models import Article, Story


class ArticleAdminAttributionTests(SimpleTestCase):
    def setUp(self):
        self.admin = ArticleAdmin(Article, AdminSite())
        self.request = RequestFactory().post("/")
        self.request.user = MagicMock(is_authenticated=True)

    def test_direct_add_records_only_authenticated_creator(self):
        user = self.request.user
        for actor, expected in [(user, user), (None, None), (MagicMock(is_authenticated=False), None)]:
            with self.subTest(actor=actor):
                self.request.user = actor
                article = MagicMock(spec=Article, classified_by_user=None)
                self.admin.save_model(self.request, article, None, change=False)
                self.assertIs(article.added_by_user, expected)
                self.assertIsNone(article.classified_by_user)
                article.save.assert_called_once_with()

    def test_edit_preserves_existing_or_missing_creator(self):
        for original in (None, MagicMock()):
            with self.subTest(original=original):
                article = MagicMock(spec=Article, added_by_user=original)
                self.admin.save_model(self.request, article, None, change=True)
                self.assertIs(article.added_by_user, original)
                article.save.assert_called_once_with()

    def test_attribution_fields_are_read_only_on_add_and_edit(self):
        for obj in (None, Article(pk=1)):
            fields = self.admin.get_readonly_fields(self.request, obj)
            self.assertIn("added_by_user", fields)
            self.assertIn("classified_by_user", fields)


class StoryAdminFieldsetTests(SimpleTestCase):

    def setUp(self):
        self.admin = StoryAdmin(Story, AdminSite())
        self.request = RequestFactory().get("/admin/stories/story/")

        # Representative fieldsets returned by Django's ModelAdmin.
        self.fieldsets = [
            (None, {
                "fields": ("status",)
            }),
            ("Current Revision", {
                "fields": (
                    "editing_revision",
                    "editing_revision_status",
                    "review_feedback",
                )
            }),
            ("Published Revision", {
                "fields": ("publishedrevisionnum",)
            }),
        ]

    # ---------------------------------------------------------
    # Test Helpers
    # ---------------------------------------------------------

    def create_mock_story(
        self,
        current_status="Draft",
        current_revision_num=1,
        published_revision_num=None,
        story_status="Draft",
    ):
        """Create a mock story with configurable revision information."""

        story = MagicMock(spec=Story)

        story.status = story_status
        story.currentrevisionnum = current_revision_num
        story.publishedrevisionnum = published_revision_num

        revision = MagicMock()
        revision.status = current_status

        # Simulate retrieving the current revision.
        story.revisions.filter.return_value.first.return_value = (
            revision if current_status is not None else None
        )

        return story

    def get_fieldsets(self, story=None, can_edit=True):
        """Retrieve fieldsets while mocking Django and permissions."""

        with (
            patch.object(
                ModelAdmin,
                "get_fieldsets",
                return_value=self.fieldsets,
            ),
            patch.object(
                self.admin,
                "has_change_permission",
                return_value=can_edit,
            ),
        ):
            return self.admin.get_fieldsets(self.request, story)

    def get_current_fields(self, fieldsets):
        """Retrieve the fields belonging to the current revision."""

        for name, options in fieldsets:
            if name and name.startswith("Current Revision"):
                return options["fields"]

        self.fail("Current Revision fieldset was not found.")

    # ---------------------------------------------------------
    # Review Feedback Tests
    # ---------------------------------------------------------

    def test_feedback_hidden_for_non_rejected_revisions(self):
        """Non-rejected revisions do not display review feedback."""

        for status in ("Draft", "Published"):
            with self.subTest(status=status):
                story = self.create_mock_story(current_status=status)

                fieldsets = self.get_fieldsets(story)
                fields = self.get_current_fields(fieldsets)

                self.assertNotIn("review_feedback", fields)
                self.assertNotIn("current_review_feedback", fields)

    def test_feedback_editable_for_rejected_revision(self):
        """Editable rejected revisions display the feedback input."""

        story = self.create_mock_story(current_status="Rejected")

        fieldsets = self.get_fieldsets(story, can_edit=True)
        fields = self.get_current_fields(fieldsets)

        self.assertIn("review_feedback", fields)
        self.assertNotIn("current_review_feedback", fields)

    def test_feedback_readonly_for_rejected_revision(self):
        """Read-only rejected revisions display read-only feedback."""

        story = self.create_mock_story(current_status="Rejected")

        fieldsets = self.get_fieldsets(story, can_edit=False)
        fields = self.get_current_fields(fieldsets)

        self.assertNotIn("review_feedback", fields)
        self.assertIn("current_review_feedback", fields)

    def test_feedback_hidden_for_readonly_non_rejected_revisions(self):
        """Read-only non-rejected revisions do not display feedback."""

        for status in ("Draft", "Published"):
            with self.subTest(status=status):
                story = self.create_mock_story(current_status=status)

                fieldsets = self.get_fieldsets(story, can_edit=False)
                fields = self.get_current_fields(fieldsets)

                self.assertNotIn("review_feedback", fields)
                self.assertNotIn("current_review_feedback", fields)

    def test_feedback_field_already_absent(self):
        """Removing an already absent feedback field does not fail."""

        # Reproduce the condition that previously caused a ValueError.
        self.fieldsets[1][1]["fields"] = (
            "editing_revision",
            "editing_revision_status",
        )

        story = self.create_mock_story(current_status="Draft")

        fieldsets = self.get_fieldsets(story)
        fields = self.get_current_fields(fieldsets)

        self.assertNotIn("review_feedback", fields)
        self.assertNotIn("current_review_feedback", fields)

    # ---------------------------------------------------------
    # Editing Permission Tests
    # ---------------------------------------------------------

    def test_editable_story_retains_tracking_fields(self):
        """Editable stories retain stale-form tracking fields."""

        for status in ("Draft", "Rejected", "Published"):
            with self.subTest(status=status):
                story = self.create_mock_story(current_status=status)

                fieldsets = self.get_fieldsets(story, can_edit=True)
                fields = self.get_current_fields(fieldsets)

                self.assertIn("editing_revision", fields)
                self.assertIn("editing_revision_status", fields)

    def test_readonly_story_removes_tracking_fields(self):
        """Read-only stories remove stale-form tracking fields."""

        for status in ("Draft", "Rejected", "Published"):
            with self.subTest(status=status):
                story = self.create_mock_story(current_status=status)

                fieldsets = self.get_fieldsets(story, can_edit=False)
                fields = self.get_current_fields(fieldsets)

                self.assertNotIn("editing_revision", fields)
                self.assertNotIn("editing_revision_status", fields)

    def test_archived_story_with_rejected_revision(self):
        """A read-only archived story displays rejected feedback."""

        story = self.create_mock_story(
            current_status="Rejected",
            current_revision_num=2,
            published_revision_num=1,
            story_status="Archived",
        )

        fieldsets = self.get_fieldsets(story, can_edit=False)
        fields = self.get_current_fields(fieldsets)

        self.assertIn("current_review_feedback", fields)
        self.assertNotIn("review_feedback", fields)
        self.assertNotIn("editing_revision", fields)
        self.assertNotIn("editing_revision_status", fields)

    # ---------------------------------------------------------
    # Fieldset Heading Tests
    # ---------------------------------------------------------

    def test_current_revision_heading_includes_status(self):
        """The current revision heading includes its status."""

        for status in ("Draft", "Rejected", "Published"):
            with self.subTest(status=status):
                story = self.create_mock_story(current_status=status)

                fieldsets = self.get_fieldsets(story)
                headings = [name for name, _ in fieldsets]

                self.assertIn(
                    f"Current Revision ({status})",
                    headings,
                )

    def test_published_revision_heading_includes_number(self):
        """The published revision heading includes its number."""

        story = self.create_mock_story(
            current_revision_num=3,
            published_revision_num=2,
        )

        fieldsets = self.get_fieldsets(story)
        headings = [name for name, _ in fieldsets]

        self.assertIn("Published Revision (2)", headings)

    def test_unpublished_story_heading_displays_none(self):
        """Unpublished stories display None in the published heading."""

        story = self.create_mock_story(
            published_revision_num=None,
        )

        fieldsets = self.get_fieldsets(story)
        headings = [name for name, _ in fieldsets]

        self.assertIn("Published Revision (None)", headings)

    # ---------------------------------------------------------
    # Missing Object and Revision Tests
    # ---------------------------------------------------------

    def test_no_story_returns_original_fieldsets(self):
        """Requests without a story return the original fieldsets."""

        fieldsets = self.get_fieldsets(story=None)

        self.assertEqual(fieldsets, self.fieldsets)

    def test_story_without_current_revision(self):
        """Stories without a current revision hide feedback."""

        story = self.create_mock_story(
            current_status=None,
            current_revision_num=None,
        )

        fieldsets = self.get_fieldsets(story)
        headings = [name for name, _ in fieldsets]
        fields = self.get_current_fields(fieldsets)

        self.assertIn("Current Revision", headings)
        self.assertNotIn("review_feedback", fields)

        # No revision lookup should occur without a revision number.
        story.revisions.filter.assert_not_called()

    def test_current_revision_not_found(self):
        """A missing current revision does not cause an exception."""

        story = self.create_mock_story(
            current_status=None,
            current_revision_num=5,
        )

        fieldsets = self.get_fieldsets(story)
        headings = [name for name, _ in fieldsets]
        fields = self.get_current_fields(fieldsets)

        self.assertIn("Current Revision", headings)
        self.assertNotIn("review_feedback", fields)

        story.revisions.filter.assert_called_once_with(
            revisionnum=5
        )

    # ---------------------------------------------------------
    # Fieldset Configuration Integrity Tests
    # ---------------------------------------------------------

    def test_unrelated_fieldsets_remain_unchanged(self):
        """Unrelated fieldsets are preserved."""

        story = self.create_mock_story()

        fieldsets = self.get_fieldsets(story)

        self.assertEqual(fieldsets[0], self.fieldsets[0])

    def test_original_fieldsets_are_not_modified(self):
        """Dynamic fieldset construction preserves the originals."""

        original_fieldsets = deepcopy(self.fieldsets)

        for status in ("Draft", "Rejected", "Published"):
            for can_edit in (True, False):
                with self.subTest(
                    status=status,
                    can_edit=can_edit,
                ):
                    story = self.create_mock_story(
                        current_status=status
                    )

                    self.get_fieldsets(story, can_edit=can_edit)

                    self.assertEqual(
                        self.fieldsets,
                        original_fieldsets,
                    )

    def test_repeated_requests_do_not_leak_fieldset_changes(self):
        """One request's fieldset changes do not affect later requests."""

        draft_story = self.create_mock_story(
            current_status="Draft"
        )

        rejected_story = self.create_mock_story(
            current_status="Rejected"
        )

        # First request removes feedback and editing fields.
        draft_fieldsets = self.get_fieldsets(
            draft_story,
            can_edit=False,
        )

        # Second request should still receive all editable fields.
        rejected_fieldsets = self.get_fieldsets(
            rejected_story,
            can_edit=True,
        )

        draft_fields = self.get_current_fields(draft_fieldsets)
        rejected_fields = self.get_current_fields(rejected_fieldsets)

        self.assertNotIn("review_feedback", draft_fields)
        self.assertNotIn("editing_revision", draft_fields)

        self.assertIn("review_feedback", rejected_fields)
        self.assertIn("editing_revision", rejected_fields)
        self.assertIn("editing_revision_status", rejected_fields)
        self.assertNotIn("current_review_feedback", rejected_fields)

class ChangeStoryAttributionTests(SimpleTestCase):
    def setUp(self):
        self.admin = StoryAdmin(Story, AdminSite())
        self.story = SimpleNamespace(
            pk=1, currentrevisionnum=3, publishedrevisionnum=2, revisions=MagicMock()
        )
        self.query = self.story.revisions.filter.return_value

    def test_separate_revision_attribution_in_one_lookup(self):
        self.query.select_related.return_value = [
            SimpleNamespace(revisionnum=1, created_by_user=SimpleNamespace(username="original")),
            SimpleNamespace(
                revisionnum=2, status="Published", generation_model="model-a",
                created_by_user=SimpleNamespace(username="writer-a"),
                reviewed_by_user=SimpleNamespace(username="editor-a"),
            ),
            SimpleNamespace(
                revisionnum=3, status="Rejected", generation_model="model-b",
                created_by_user=SimpleNamespace(username="writer-b"),
                reviewed_by_user=SimpleNamespace(username="editor-b"),
            ),
        ]
        self.assertEqual(self.admin.story_creator(self.story), "original")
        self.assert_metadata(self.admin.current_revision_metadata(self.story),
                             "writer-b", "model-b", "editor-b")
        self.assert_metadata(self.admin.published_revision_metadata(self.story),
                             "writer-a", "model-a", "editor-a")
        self.story.revisions.filter.assert_called_once_with(revisionnum__in={1, 2, 3})
        self.query.select_related.assert_called_once_with("created_by_user", "reviewed_by_user")

    def test_missing_original_and_null_attribution(self):
        self.query.select_related.return_value = [
            SimpleNamespace(
                revisionnum=num, status=status, created_by_user=None,
                generation_model=None, reviewed_by_user=None,
            )
            for num, status in [(2, "Published"), (3, "Draft")]
        ]
        self.assertEqual(self.admin.story_creator(self.story), "Unknown")
        self.assert_metadata(self.admin.current_revision_metadata(self.story),
                             "Unknown", "Unknown", "Not reviewed")
        self.assert_metadata(self.admin.published_revision_metadata(self.story),
                             "Unknown", "Unknown", "Unknown")

    def assert_metadata(self, html, creator, model, reviewer):
        self.assertHTMLEqual(html, f"""
            <details>
                <summary>Revision metadata</summary>
                <dl>
                    <dt>Created by</dt><dd>{creator}</dd>
                    <dt>Generation model</dt><dd>{model}</dd>
                    <dt>Reviewed by</dt><dd>{reviewer}</dd>
                </dl>
            </details>
        """)

    def test_metadata_escapes_saved_values(self):
        self.query.select_related.return_value = [
            SimpleNamespace(
                revisionnum=3, generation_model="<model>",
                created_by_user=SimpleNamespace(username="<writer>"),
                reviewed_by_user=SimpleNamespace(username="<editor>"),
            )
        ]
        html = self.admin.current_revision_metadata(self.story)
        for value in ("writer", "model", "editor"):
            self.assertIn(f"&lt;{value}&gt;", html)

    def test_metadata_is_read_only_and_last_in_each_revision_fieldset(self):
        sections = dict(self.admin.fieldsets)
        self.assertIn("story_creator", sections["Story Information"]["fields"])
        self.assertIn("story_creator", self.admin.readonly_fields)
        self.assertNotIn("collapse", sections["Current Revision"].get("classes", []))
        self.assertIn("collapse", sections["Published Revision"]["classes"])
        for section in ("current", "published"):
            field = f"{section}_revision_metadata"
            fields = sections[f"{section.title()} Revision"]["fields"]
            self.assertEqual(fields[-1], field)
            self.assertIn(field, self.admin.readonly_fields)


class StorySourceButtonTests(SimpleTestCase):
    @patch("stories.admin.RevisionArticle.objects.filter")
    def test_each_source_opens_its_article_in_a_new_tab(self, links):
        admin = StoryAdmin(Story, AdminSite())
        story = Story(pk=1, currentrevisionnum=3, publishedrevisionnum=2)
        articles = [
            Article(pk=pk, title=f"News & updates {pk}", link=f"https://example.com/{pk}")
            for pk in (12, 34)
        ]
        links.return_value.select_related.return_value = [
            SimpleNamespace(articleid=article) for article in articles
        ]
        for display, number in ((admin.current_sources, 3), (admin.published_sources, 2)):
            html = display(story)
            links.assert_called_with(storyid=story, revisionnum=number)
            self.assertEqual(html.count(">Manage article</a>"), 2)
            for article in articles:
                url = reverse("admin:stories_article_change", args=[article.pk])
                self.assertIn(f'href="{article.link}"', html)
                self.assertIn(f'href="{url}" target="_blank" rel="noopener noreferrer"', " ".join(html.split()))
                self.assertIn(f"Manage article: News &amp; updates {article.pk}", html)


class RevisionHistoryTests(SimpleTestCase):
    @patch("stories.admin.RevisionArticle.objects.filter")
    @patch("stories.admin.StoryRevision.objects.filter")
    def render_history(self, revision, revisions, links, *, sources=()):
        site = AdminSite()
        site.each_context = MagicMock(return_value={})
        admin = StoryAdmin(Story, site)
        story = Story(storyid=1, currentrevisionnum=1)
        admin.get_object = MagicMock(return_value=story)
        admin.has_view_or_change_permission = MagicMock(return_value=True)
        revisions.return_value.select_related.return_value.order_by.return_value = [revision]
        links.return_value.select_related.return_value = [
            SimpleNamespace(revisionnum=revision.revisionnum, articleid=article)
            for article in sources
        ]

        response = admin.revision_history_view(RequestFactory().get("/"), 1)
        revisions.return_value.select_related.assert_called_once_with(
            "created_by_user", "reviewed_by_user"
        )
        revisions.return_value.select_related.return_value.order_by.assert_called_once_with(
            "-revisionnum"
        )
        return response

    def test_history_source_has_article_management_link(self):
        response = self.render_history(
            SimpleNamespace(revisionnum=1, status="Published"),
            sources=[Article(pk=42, title="News", link="https://example.com/news")],
        )
        self.assertContains(response, reverse("admin:stories_article_change", args=[42]))
        self.assertContains(response, "Manage article</a>")

    def test_saved_attribution(self):
        response = self.render_history(SimpleNamespace(
            revisionnum=1, status="Published",
            created_by_user=SimpleNamespace(username="writer"),
            generation_model="saved-model-v1",
            reviewed_by_user=SimpleNamespace(username="editor"),
        ))
        self.assertContains(response, "<p><strong>Created by:</strong> writer</p>", html=True)
        self.assertContains(response, "<p><strong>Generation model:</strong> saved-model-v1</p>", html=True)
        self.assertContains(response, "<p><strong>Reviewed by:</strong> editor</p>", html=True)

    def test_missing_attribution(self):
        for status in ("Published", "Rejected", "Draft"):
            with self.subTest(status=status):
                response = self.render_history(SimpleNamespace(
                    revisionnum=1, status=status, created_by_user=None,
                    generation_model=None, reviewed_by_user=None,
                ))
                reviewer = "Not reviewed" if status == "Draft" else "Unknown"
                self.assertContains(response, "<p><strong>Created by:</strong> Unknown</p>", html=True)
                self.assertContains(response, "<p><strong>Generation model:</strong> Unknown</p>", html=True)
                self.assertContains(response, f"<p><strong>Reviewed by:</strong> {reviewer}</p>", html=True)


class StoryAdminReviewerTests(SimpleTestCase):
    def setUp(self):
        self.admin = StoryAdmin(Story, AdminSite())
        self.request = RequestFactory().post(
            "/", {"expected_revision_num": "3", "feedback": "Check sources."}
        )
        self.request.user = MagicMock(is_authenticated=True)
        self.request.user.has_perm.return_value = True
        self.story = MagicMock(pk=1, currentrevisionnum=3, status="Draft")
        self.story.revisions.filter.return_value.first.return_value = MagicMock(
            revisionnum=3, status="Draft"
        )
        self.admin.get_object = MagicMock(return_value=self.story)

    @patch("stories.admin.messages.success")
    @patch("stories.admin.approve_revision")
    def test_single_approval_passes_reviewer(self, approve, success):
        self.admin.approve_revision_view(self.request, 1)
        approve.assert_called_once_with(
            1, expected_revision_num=3, reviewed_by_user=self.request.user
        )

    @patch("stories.admin.messages.success")
    @patch("stories.admin.reject_revision")
    def test_rejection_passes_reviewer(self, reject, success):
        self.admin.reject_revision_view(self.request, 1)
        reject.assert_called_once_with(
            1, feedback="Check sources.", expected_revision_num=3,
            reviewed_by_user=self.request.user,
        )

    @patch("stories.admin.approve_revision")
    def test_bulk_approval_passes_reviewer_for_each_story(self, approve):
        self.admin.message_user = MagicMock()
        other = MagicMock(pk=2, currentrevisionnum=5, status="Draft")
        self.admin.approve_revision(self.request, [self.story, other])
        self.assertEqual(approve.call_count, 2)
        for story in (self.story, other):
            approve.assert_any_call(
                story.pk, expected_revision_num=story.currentrevisionnum,
                reviewed_by_user=self.request.user,
            )


class StoryAdminArticleLookupTests(SimpleTestCase):
    """Admin Article Lookup and Classification Detection"""

    def setUp(self):
        # Initialize the StoryAdmin and request factory.
        self.admin = StoryAdmin(Story, AdminSite())
        self.factory = RequestFactory()
        self.url = "/admin/stories/story/check-article/"

        # Define sample article content and an existing article.
        self.text = "The council approved the proposal."
        self.article = MagicMock()
        self.article.ispaywalled = None

        # Mock administrator permissions.
        permission_patch = patch.object(
            self.admin,
            "has_change_permission",
            return_value=True,
        )
        self.mock_permission = permission_patch.start()
        self.addCleanup(permission_patch.stop)

        # Mock article lookup to prevent database queries.
        lookup_patch = patch(
            "stories.admin.find_existing_article"
        )
        self.mock_lookup = lookup_patch.start()
        self.addCleanup(lookup_patch.stop)

    # ---------------------------------------------------------
    # Request and Permission Tests
    # ---------------------------------------------------------

    def test_reject_get_request(self):
        """Reject unsupported GET requests"""

        request = self.factory.get(self.url)

        response = self.admin.check_article_view(request)

        # Verify that only POST requests are accepted.
        self.assertEqual(response.status_code, 405)
        self.assertEqual(response["Allow"], "POST")

        # Verify that no article lookup occurs.
        self.mock_lookup.assert_not_called()

    def test_permission_denied(self):
        """Reject requests without administrator change permission"""

        # Simulate an administrator without change permission.
        self.mock_permission.return_value = False

        request = self.factory.post(
            self.url,
            {"text": self.text},
        )

        response = self.admin.check_article_view(request)

        # Verify that unauthorized requests return a 403 response.
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            json.loads(response.content),
            {"error": "Permission denied."},
        )

        # Prevent unauthorized access to article classifications.
        self.mock_lookup.assert_not_called()

    # ---------------------------------------------------------
    # Article Detection Tests
    # ---------------------------------------------------------

    def test_empty_article_text(self):
        """Return empty status when article text is not provided"""

        # Test missing, empty, and whitespace-only article text.
        for data in [{}, {"text": ""}, {"text": "   \n\t"}]:
            with self.subTest(data=data):
                request = self.factory.post(self.url, data)

                response = self.admin.check_article_view(request)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    json.loads(response.content),
                    {"status": "empty"},
                )

        # Verify that empty inputs do not trigger database lookups.
        self.mock_lookup.assert_not_called()

    def test_new_article(self):
        """Identify an article that does not already exist"""

        # Simulate an unsuccessful article lookup.
        self.mock_lookup.return_value = None

        request = self.factory.post(
            self.url,
            {"text": self.text},
        )

        response = self.admin.check_article_view(request)

        # Verify that the article is identified as new.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            json.loads(response.content),
            {"status": "new"},
        )

        self.mock_lookup.assert_called_once_with(self.text)

    def test_existing_unrated_article(self):
        """Identify an existing article without a classification"""

        self.mock_lookup.return_value = self.article

        # Test both missing and empty classification labels.
        for label, paywalled in ((None, True), ("", False), (None, None)):
            with self.subTest(label=label):
                self.article.biascategory = label
                self.article.ispaywalled = paywalled

                request = self.factory.post(
                    self.url,
                    {"text": self.text},
                )

                response = self.admin.check_article_view(request)

                # Verify that existing unrated articles are
                # distinguished from completely new articles.
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    json.loads(response.content),
                    {"status": "unrated", "ispaywalled": paywalled},
                )

    # ---------------------------------------------------------
    # Existing Classification Tests
    # ---------------------------------------------------------

    def test_existing_classified_article(self):
        """Return the existing classification label and confidence"""

        self.mock_lookup.return_value = self.article

        # Test political, nonpolitical, and unclear classifications.
        for label, paywalled in (("Lean left", True), ("Neutral", False), ("Unclear", None)):
            with self.subTest(label=label):
                self.article.biascategory = label
                self.article.ispaywalled = paywalled
                self.article.biasconfidence = 0.85

                request = self.factory.post(
                    self.url,
                    {"text": self.text},
                )

                response = self.admin.check_article_view(request)

                # Verify that stored classification metadata
                # is returned to the administrator.
                self.assertEqual(response.status_code, 200)
                self.assertEqual(
                    json.loads(response.content),
                    {
                        "status": "existing",
                        "ispaywalled": paywalled,
                        "label": label,
                        "confidence": 0.85,
                    },
                )

    def test_existing_article_without_confidence(self):
        """Return existing classifications without confidence scores"""

        # Simulate a legacy or manually classified article
        # that does not have a stored confidence score.
        self.article.biascategory = "Center"
        self.article.biasconfidence = None
        self.mock_lookup.return_value = self.article

        request = self.factory.post(
            self.url,
            {"text": self.text},
        )

        response = self.admin.check_article_view(request)

        # Verify that missing confidence does not prevent
        # retrieval of the existing classification.
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            json.loads(response.content),
            {
                "status": "existing",
                "ispaywalled": None,
                "label": "Center",
                "confidence": None,
            },
        )
