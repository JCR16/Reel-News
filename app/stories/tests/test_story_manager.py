# Source Attribution
# Reel News team: Tests source linking, story creation, revision generation, and regeneration.
# Test framework: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from unittest.mock import MagicMock, patch, call
from datetime import datetime, timezone

from django.test import SimpleTestCase

from stories.models import (
    Story,
    StoryRevision,
    Article,
    ArticleText,
    Publisher,
    RevisionArticle,
)

from stories.services.story_manager import (
    create_story,
    create_story_revision,
    link_revision_article,
    generate_and_save_story,
    generate_and_save_revision,
    regenerate_rejected_revision,
    get_or_classify_article_bias,
)

from stories.services.bias_classifier import ClassifiedArticleBias

class StoryCreationTests(SimpleTestCase):
    """Story and Revision Creation"""

    def setUp(self):
        # Use a fixed timestamp for predictable assertions.
        self.now = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)

        # Create a mock story without any revisions.
        self.story = MagicMock(spec=Story)
        self.story.pk = 1
        self.story.status = "Draft"
        self.story.currentrevisionnum = None
        self.story.publishedrevisionnum = None
        self.story.datemodified = None

        # Create a mock revision.
        self.revision = MagicMock(spec=StoryRevision)
        self.revision.revisionnum = 1
        self.revision.status = "Draft"

    @patch("stories.services.story_manager.timezone.now")
    @patch("stories.services.story_manager.Story")
    def test_create_story(self, mock_story, mock_now):
        """Create a new Draft story"""

        # Simulate the current time and database creation.
        mock_now.return_value = self.now
        mock_story.objects.create.return_value = self.story

        # Create the story without opening a database transaction.
        result = create_story.__wrapped__()

        # Verify that the story was created with the correct values.
        mock_story.objects.create.assert_called_once_with(
            currentrevisionnum=None,
            datecreated=self.now,
            datemodified=self.now,
            status="Draft",
        )

        # Verify that the saved story was returned.
        self.assertIs(result, self.story)

    @patch("stories.services.story_manager.timezone.now")
    @patch("stories.services.story_manager.StoryRevision")
    def test_create_first_revision(self, mock_revision, mock_now):
        """Create the first revision of a story"""

        mock_now.return_value = self.now
        mock_revision.objects.create.return_value = self.revision

        # Create the first revision.
        user = MagicMock(is_authenticated=True)
        result = create_story_revision.__wrapped__(
            self.story,
            headline="Initial headline",
            summary="Initial summary.",
            created_by_user=user,
            generation_model="test-model",
        )

        # Verify that revision numbering starts at 1.
        mock_revision.objects.create.assert_called_once_with(
            storyid=self.story,
            revisionnum=1,
            datecreated=self.now,
            headline="Initial headline",
            summary="Initial summary.",
            created_by_user=user,
            generation_model="test-model",
        )

        # Verify that the story now references its first revision.
        self.assertEqual(self.story.currentrevisionnum, 1)
        self.assertEqual(self.story.datemodified, self.now)
        self.assertEqual(self.story.status, "Draft")
        self.assertIsNone(self.story.publishedrevisionnum)

        self.story.save.assert_called_once_with(
            update_fields=["currentrevisionnum", "datemodified"]
        )

        self.assertIs(result, self.revision)

    @patch("stories.services.story_manager.timezone.now")
    @patch("stories.services.story_manager.StoryRevision")
    def test_increment_revision_number(self, mock_revision, mock_now):
        """Increment an existing revision number"""

        # Test several existing revision numbers.
        for current_number in [1, 5, 10]:
            with self.subTest(current_revision=current_number):

                # Reset mocks between scenarios.
                self.setUp()
                mock_revision.reset_mock()
                mock_now.reset_mock()

                self.story.currentrevisionnum = current_number
                self.revision.revisionnum = current_number + 1

                mock_now.return_value = self.now
                mock_revision.objects.create.return_value = self.revision

                result = create_story_revision.__wrapped__(
                    self.story,
                    headline="Updated headline",
                    summary="Updated summary.",
                )

                # Verify that the revision number increased by one.
                mock_revision.objects.create.assert_called_once_with(
                    storyid=self.story,
                    revisionnum=current_number + 1,
                    datecreated=self.now,
                    headline="Updated headline",
                    summary="Updated summary.",
                    created_by_user=None,
                    generation_model=None,
                )

                self.assertEqual(
                    self.story.currentrevisionnum,
                    current_number + 1,
                )
                self.assertEqual(self.story.datemodified, self.now)
                self.assertEqual(self.story.status, "Draft")
                self.assertIsNone(self.story.publishedrevisionnum)

                self.story.save.assert_called_once_with(
                    update_fields=["currentrevisionnum", "datemodified"]
                )

                self.assertIs(result, self.revision)

    @patch("stories.services.story_manager.timezone.now")
    @patch("stories.services.story_manager.StoryRevision")
    def test_preserve_published_revision(self, mock_revision, mock_now):
        """Preserve the published revision when creating a new revision"""

        # Simulate a story with an existing published revision.
        self.story.status = "Published"
        self.story.currentrevisionnum = 2
        self.story.publishedrevisionnum = 1
        self.revision.revisionnum = 3

        mock_now.return_value = self.now
        mock_revision.objects.create.return_value = self.revision

        result = create_story_revision.__wrapped__(
            self.story,
            headline="New headline",
            summary="New summary.",
            created_by_user=MagicMock(is_authenticated=False),
        )

        # Verify that the new revision was created.
        mock_revision.objects.create.assert_called_once_with(
            storyid=self.story,
            revisionnum=3,
            datecreated=self.now,
            headline="New headline",
            summary="New summary.",
            created_by_user=None,
            generation_model=None,
        )

        # Only the current revision pointer should advance.
        self.assertEqual(self.story.currentrevisionnum, 3)
        self.assertEqual(self.story.publishedrevisionnum, 1)
        self.assertEqual(self.story.status, "Published")
        self.assertEqual(self.story.datemodified, self.now)

        self.story.save.assert_called_once_with(
            update_fields=["currentrevisionnum", "datemodified"]
        )

        self.assertIs(result, self.revision)

    @patch("stories.services.story_manager.timezone.now")
    @patch("stories.services.story_manager.StoryRevision")
    def test_revision_creation_failure(self, mock_revision, mock_now):
        """Preserve story state when revision creation fails"""

        self.story.currentrevisionnum = 1
        mock_now.return_value = self.now

        # Simulate an exception during revision creation.
        mock_revision.objects.create.side_effect = RuntimeError(
            "Revision creation failed."
        )

        # Verify that the exception is propagated.
        with self.assertRaisesMessage(
            RuntimeError,
            "Revision creation failed.",
        ):
            create_story_revision.__wrapped__(
                self.story,
                headline="New headline",
                summary="New summary.",
            )

        # Verify that the story was not updated.
        self.assertEqual(self.story.currentrevisionnum, 1)
        self.assertEqual(self.story.status, "Draft")
        self.assertIsNone(self.story.publishedrevisionnum)
        self.assertIsNone(self.story.datemodified)

        self.story.save.assert_not_called()


class ArticleLinkingTests(SimpleTestCase):
    """Revision Article Linking"""

    def setUp(self):
        # Create the mock story and revision.
        self.story = MagicMock(spec=Story)
        self.story.pk = 1

        self.revision = MagicMock(spec=StoryRevision)
        self.revision.revisionnum = 2

        # Create the mock publisher and article.
        self.revision.created_by_user = MagicMock(is_authenticated=True)
        self.publisher = MagicMock(spec=Publisher)
        self.publisher.pk = 5

        self.article = MagicMock(spec=Article)
        self.article.pk = 10

        # Create the mock article text and revision relationship.
        self.article_text = MagicMock(spec=ArticleText)
        self.revision_link = MagicMock(spec=RevisionArticle)

        # Simulate the source article data supplied to the service.
        self.article_data = {
            "title": "Example Article",
            "link": "https://example.com/article",
            "text": "This is the original article text.",
            "publisher_id": 5,
            "ispaywalled": False,
        }

    @patch("stories.services.story_manager.RevisionArticle")
    @patch("stories.services.story_manager.ArticleText")
    @patch("stories.services.story_manager.Article")
    @patch("stories.services.story_manager.get_or_create_article")
    @patch("stories.services.story_manager.Publisher")
    def test_link_article(
        self,
        mock_publisher,
        mock_get_article,
        mock_article,
        mock_article_text,
        mock_revision_article,
    ):
        """Link an article to a story revision"""

        # Simulate publisher and article retrieval.
        mock_publisher.objects.get.return_value = self.publisher
        mock_get_article.return_value = self.article

        # Simulate retrieving the locked article.
        mock_article.objects.select_for_update.return_value.get.return_value = (
            self.article
        )

        # Simulate storing the article text.
        mock_article_text.objects.update_or_create.return_value = (
            self.article_text,
            True,
        )

        # Simulate creating the revision relationship.
        mock_revision_article.objects.get_or_create.return_value = (
            self.revision_link,
            True,
        )

        result = link_revision_article(
            self.story,
            self.revision,
            self.article_data,
        )

        # Verify that the correct publisher was retrieved.
        mock_publisher.objects.get.assert_called_once_with(
            publisherid=5
        )

        # Verify that the correct article data was supplied.
        mock_get_article.assert_called_once_with(
            title="Example Article",
            link="https://example.com/article",
            text="This is the original article text.",
            publisher=self.publisher,
            ispaywalled=False,
            paywall_auto=False,
            added_by_user=self.revision.created_by_user,
        )

        # Verify that the article was locked.
        mock_article.objects.select_for_update.assert_called_once_with()
        mock_article.objects.select_for_update.return_value.get.assert_called_once_with(
            pk=10
        )

        # Verify that the original source text was retained.
        mock_article_text.objects.update_or_create.assert_called_once_with(
            articleid=self.article,
            defaults={"text": "This is the original article text."},
        )

        # Verify that the article was linked to the correct revision.
        mock_revision_article.objects.get_or_create.assert_called_once_with(
            articleid=self.article,
            storyid=self.story,
            revisionnum=2,
        )

        self.assertIs(result, self.revision_link)

    @patch("stories.services.story_manager.RevisionArticle")
    @patch("stories.services.story_manager.ArticleText")
    @patch("stories.services.story_manager.Article")
    @patch("stories.services.story_manager.get_or_create_article")
    @patch("stories.services.story_manager.Publisher")
    def test_reuse_existing_article_relationship(
        self,
        mock_publisher,
        mock_get_article,
        mock_article,
        mock_article_text,
        mock_revision_article,
    ):
        """Reuse an existing article relationship"""

        mock_publisher.objects.get.return_value = self.publisher
        mock_get_article.return_value = self.article

        mock_article.objects.select_for_update.return_value.get.return_value = (
            self.article
        )

        # Test both restoring missing text and updating existing text.
        for text_created in [True, False]:
            with self.subTest(text_created=text_created):

                mock_article_text.reset_mock()
                mock_revision_article.reset_mock()

                mock_article_text.objects.update_or_create.return_value = (
                    self.article_text,
                    text_created,
                )

                # False indicates that the relationship already exists.
                mock_revision_article.objects.get_or_create.return_value = (
                    self.revision_link,
                    False,
                )

                result = link_revision_article(
                    self.story,
                    self.revision,
                    self.article_data,
                )

                # Verify that source text is stored even when
                # the article relationship already exists.
                mock_article_text.objects.update_or_create.assert_called_once_with(
                    articleid=self.article,
                    defaults={
                        "text": "This is the original article text."
                    },
                )

                mock_revision_article.objects.get_or_create.assert_called_once_with(
                    articleid=self.article,
                    storyid=self.story,
                    revisionnum=2,
                )

                # Verify that the existing relationship was returned.
                self.assertIs(result, self.revision_link)

    @patch("stories.services.story_manager.RevisionArticle")
    @patch("stories.services.story_manager.ArticleText")
    @patch("stories.services.story_manager.Article")
    @patch("stories.services.story_manager.get_or_create_article")
    @patch("stories.services.story_manager.Publisher")
    def test_link_article_missing_publisher(
        self,
        mock_publisher,
        mock_get_article,
        mock_article,
        mock_article_text,
        mock_revision_article,
    ):
        """Prevent article linking when the publisher does not exist"""

        # Simulate the publisher not existing.
        mock_publisher.objects.get.side_effect = Publisher.DoesNotExist

        with self.assertRaises(Publisher.DoesNotExist):
            link_revision_article(
                self.story,
                self.revision,
                self.article_data,
            )

        mock_publisher.objects.get.assert_called_once_with(
            publisherid=5
        )

        # Verify that no article operations were attempted.
        mock_get_article.assert_not_called()
        mock_article.objects.select_for_update.assert_not_called()
        mock_article_text.objects.update_or_create.assert_not_called()
        mock_revision_article.objects.get_or_create.assert_not_called()

    @patch("stories.services.story_manager.RevisionArticle")
    @patch("stories.services.story_manager.ArticleText")
    @patch("stories.services.story_manager.Article")
    @patch("stories.services.story_manager.get_or_create_article")
    @patch("stories.services.story_manager.Publisher")
    def test_article_linking_operation_order(
        self,
        mock_publisher,
        mock_get_article,
        mock_article,
        mock_article_text,
        mock_revision_article,
    ):
        """Article linking operation order"""

        mock_publisher.objects.get.return_value = self.publisher
        mock_get_article.return_value = self.article

        mock_article.objects.select_for_update.return_value.get.return_value = (
            self.article
        )

        mock_article_text.objects.update_or_create.return_value = (
            self.article_text,
            True,
        )

        mock_revision_article.objects.get_or_create.return_value = (
            self.revision_link,
            True,
        )

        self.revision.created_by_user = None
        # Attach the individual mocks to a shared parent so
        # calls can be tracked across multiple components.
        operations = MagicMock()

        operations.attach_mock(
            mock_publisher.objects.get,
            "get_publisher",
        )
        operations.attach_mock(
            mock_get_article,
            "get_article",
        )
        operations.attach_mock(
            mock_article.objects.select_for_update,
            "lock_article",
        )
        operations.attach_mock(
            mock_article_text.objects.update_or_create,
            "store_text",
        )
        operations.attach_mock(
            mock_revision_article.objects.get_or_create,
            "link_article",
        )

        link_revision_article(
            self.story,
            self.revision,
            self.article_data,
        )

        # Verify that operations occurred in the correct order.
        self.assertEqual(
            operations.mock_calls,
            [
                call.get_publisher(publisherid=5),
                call.get_article(
                    title="Example Article",
                    link="https://example.com/article",
                    text="This is the original article text.",
                    publisher=self.publisher,
                    ispaywalled=False,
                    paywall_auto=False,
                    added_by_user=None,
                ),
                call.lock_article(),
                call.lock_article().get(pk=10),
                call.store_text(
                    articleid=self.article,
                    defaults={
                        "text": "This is the original article text."
                    },
                ),
                call.link_article(
                    articleid=self.article,
                    storyid=self.story,
                    revisionnum=2,
                ),
            ],
        )


class StoryGenerationTests(SimpleTestCase):
    """Initial Story Generation"""

    def setUp(self):
        # Simulate two source articles supplied by an administrator.
        self.articles = [
            {
                "title": "First Article",
                "link": "https://example.com/first",
                "text": "First article content.",
                "publisher_id": 1,
            },
            {
                "title": "Second Article",
                "link": "https://example.com/second",
                "text": "Second article content.",
                "publisher_id": 2,
            },
        ]

        # Simulate the structured article classification response.
        self.bias_result = ClassifiedArticleBias(
            classification_model="test-decision-model",
            label="Center",
            confidence=0.85,
            is_political=True,
        )

        # Expected article data after framing classification.
        self.classified_articles = [
            {**article, "bias_result": self.bias_result}
            for article in self.articles
        ]

        # Simulate Gemini's generated response.
        self.generated = {
            "headline": "Generated headline",
            "summary": "Generated neutral summary.",
            "generation_model": "test-model",
        }

        # Create the mock story and initial revision.
        self.story = MagicMock(spec=Story)
        self.story.pk = 1
        self.story.status = "Draft"

        self.revision = MagicMock(spec=StoryRevision)
        self.revision.revisionnum = 1
        self.revision.status = "Draft"

        # Mock the transaction context manager.
        atomic_patcher = patch(
            "stories.services.story_manager.transaction.atomic"
        )
        self.mock_atomic = atomic_patcher.start()
        self.addCleanup(atomic_patcher.stop)

        # Mock Gemini generation.
        generate_patcher = patch(
            "stories.services.story_manager.generate_story"
        )
        self.mock_generate = generate_patcher.start()
        self.addCleanup(generate_patcher.stop)

        # Mock story creation.
        story_patcher = patch(
            "stories.services.story_manager.create_story"
        )
        self.mock_create_story = story_patcher.start()
        self.addCleanup(story_patcher.stop)

        # Mock revision creation.
        revision_patcher = patch(
            "stories.services.story_manager.create_story_revision"
        )
        self.mock_create_revision = revision_patcher.start()
        self.addCleanup(revision_patcher.stop)

        # Mock article linking.
        link_patcher = patch(
            "stories.services.story_manager.link_revision_article"
        )
        self.mock_link_article = link_patcher.start()
        self.addCleanup(link_patcher.stop)

        # Configure successful default responses.
        self.mock_generate.return_value = self.generated
        self.mock_create_story.return_value = self.story
        self.mock_create_revision.return_value = self.revision

        # Mock article framing classification to avoid real
        # database queries and external AI requests.
        bias_patcher = patch(
            "stories.services.story_manager.get_or_classify_article_bias",
            return_value=self.bias_result,
        )

        self.mock_classify_bias = bias_patcher.start()
        self.addCleanup(bias_patcher.stop)

    def test_generate_story(self):
        """Generate and save a new story"""

        user = MagicMock(is_authenticated=True)
        result = generate_and_save_story(self.articles, created_by_user=user)

        # Verify that Gemini received only the source article texts.
        self.mock_generate.assert_called_once_with(
            [
                "First article content.",
                "Second article content.",
            ]
        )

        # Verify that a transaction was opened.
        self.mock_atomic.assert_called_once_with()

        # Verify that a new story was created.
        self.mock_create_story.assert_called_once_with()

        # Verify that Gemini's output was used for the initial revision.
        self.mock_create_revision.assert_called_once_with(
            self.story,
            headline="Generated headline",
            summary="Generated neutral summary.",
            created_by_user=user,
            generation_model="test-model",
        )

        # Verify that both articles were linked to the initial revision.
        self.assertEqual(
            self.mock_link_article.call_args_list,
            [
                call(self.story, self.revision, self.classified_articles[0]),
                call(self.story, self.revision, self.classified_articles[1]),
            ],
        )

        # Verify that the newly created story was returned.
        self.assertIs(result, self.story)

    def test_gemini_generation_failure(self):
        """Prevent database operations when Gemini generation fails"""

        # Simulate a failed Gemini request.
        self.mock_generate.side_effect = RuntimeError(
            "Gemini generation failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Gemini generation failed.",
        ):
            generate_and_save_story(self.articles)

        # Gemini should fail before any transaction is opened.
        self.mock_generate.assert_called_once()
        self.mock_atomic.assert_not_called()

        # Verify that no database operations were attempted.
        self.mock_create_story.assert_not_called()
        self.mock_create_revision.assert_not_called()
        self.mock_link_article.assert_not_called()

    def test_story_creation_failure(self):
        """Stop generation when story creation fails"""

        # Simulate a database error during story creation.
        self.mock_create_story.side_effect = RuntimeError(
            "Story creation failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Story creation failed.",
        ):
            generate_and_save_story(self.articles)

        # Gemini should have completed before the failure.
        self.mock_generate.assert_called_once()
        self.mock_atomic.assert_called_once_with()
        self.mock_create_story.assert_called_once_with()

        # Verify that no dependent records were created.
        self.mock_create_revision.assert_not_called()
        self.mock_link_article.assert_not_called()

    def test_revision_creation_failure(self):
        """Stop generation when initial revision creation fails"""

        # Simulate a database error during revision creation.
        self.mock_create_revision.side_effect = RuntimeError(
            "Revision creation failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Revision creation failed.",
        ):
            generate_and_save_story(self.articles)

        # Verify that generation and story creation were attempted.
        self.mock_generate.assert_called_once()
        self.mock_atomic.assert_called_once_with()
        self.mock_create_story.assert_called_once_with()

        self.mock_create_revision.assert_called_once_with(
            self.story,
            headline="Generated headline",
            summary="Generated neutral summary.",
            created_by_user=None,
            generation_model="test-model",
        )

        # No articles should be linked without a successful revision.
        self.mock_link_article.assert_not_called()

    def test_article_linking_failure(self):
        """Stop generation when article linking fails"""

        # Simulate a failure while linking the first source article.
        self.mock_link_article.side_effect = RuntimeError(
            "Article linking failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Article linking failed.",
        ):
            generate_and_save_story(self.articles)

        # Verify that the story and revision were created first.
        self.mock_create_story.assert_called_once_with()
        self.mock_create_revision.assert_called_once()

        # Verify that linking stopped after the first failure.
        self.mock_link_article.assert_called_once_with(
            self.story,
            self.revision,
            self.classified_articles[0],
        )

    def test_generation_operation_order(self):
        """Initial story generation operation order"""

        # Track calls across all mocked components.
        operations = MagicMock()

        operations.attach_mock(
            self.mock_generate,
            "generate",
        )
        operations.attach_mock(
            self.mock_atomic,
            "atomic",
        )
        operations.attach_mock(
            self.mock_create_story,
            "create_story",
        )
        operations.attach_mock(
            self.mock_create_revision,
            "create_revision",
        )
        operations.attach_mock(
            self.mock_link_article,
            "link_article",
        )

        generate_and_save_story(self.articles)

        # Verify that Gemini executes before the transaction opens
        # and all database operations occur inside the transaction.
        self.assertEqual(
            operations.mock_calls,
            [
                call.generate(
                    [
                        "First article content.",
                        "Second article content.",
                    ]
                ),
                call.atomic(),
                call.atomic().__enter__(),
                call.create_story(),
                call.create_revision(
                    self.story,
                    headline="Generated headline",
                    summary="Generated neutral summary.",
                    created_by_user=None,
                    generation_model="test-model",
                ),
                call.link_article(
                    self.story,
                    self.revision,
                    self.classified_articles[0],
                ),
                call.link_article(
                    self.story,
                    self.revision,
                    self.classified_articles[1],
                ),
                call.atomic().__exit__(None, None, None),
            ],
        )


class RevisionGenerationTests(SimpleTestCase):
    """Story Revision Generation"""

    def start_patch(self, target):
        # Start a patch and automatically remove it after the test.
        patcher = patch(f"stories.services.story_manager.{target}")
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def setUp(self):
        # Simulate the updated source articles.
        self.articles = [
            {
                "title": "Updated Article",
                "link": "https://example.com/updated",
                "text": "Updated article content.",
                "publisher_id": 1,
            },
            {
                "title": "Additional Article",
                "link": "https://example.com/additional",
                "text": "Additional article content.",
                "publisher_id": 2,
            },
        ]

        # Simulate the structured article classification response.
        self.bias_result = ClassifiedArticleBias(
            classification_model="test-decision-model",
            label="Center",
            confidence=0.85,
            is_political=True,
        )

        # Expected article data after framing classification.
        self.classified_articles = [
            {**article, "bias_result": self.bias_result}
            for article in self.articles
        ]

        # Simulate Gemini's response.
        self.generated = {
            "headline": "Updated headline",
            "summary": "Updated neutral summary.",
            "generation_model": "test-model",
        }

        # Create the story as it exists before Gemini generation.
        self.story = MagicMock(spec=Story)
        self.story.pk = 1
        self.story.status = "Draft"
        self.story.currentrevisionnum = 1
        self.story.publishedrevisionnum = None

        # Create a separate mock representing the story retrieved
        # after Gemini generation and database locking.
        self.locked_story = MagicMock(spec=Story)
        self.locked_story.pk = 1
        self.locked_story.status = "Draft"
        self.locked_story.currentrevisionnum = 1
        self.locked_story.publishedrevisionnum = None

        # Create the previous revision.
        self.previous_revision = MagicMock(spec=StoryRevision)
        self.previous_revision.revisionnum = 1
        self.previous_revision.headline = "Original headline"
        self.previous_revision.summary = "Original summary."
        self.previous_revision.status = "Draft"

        # Create the new revision.
        self.new_revision = MagicMock(spec=StoryRevision)
        self.new_revision.revisionnum = 2
        self.new_revision.status = "Draft"

        # Mock database models, services, and transaction operations.
        self.mock_story = self.start_patch("Story")
        self.mock_revision = self.start_patch("StoryRevision")
        self.mock_revision_article = self.start_patch("RevisionArticle")

        self.mock_generate = self.start_patch("generate_story")
        self.mock_create_revision = self.start_patch(
            "create_story_revision"
        )
        self.mock_link_article = self.start_patch(
            "link_revision_article"
        )
        self.mock_cleanup = self.start_patch(
            "cleanup_unused_article_text"
        )

        self.mock_atomic = self.start_patch("transaction.atomic")
        self.mock_on_commit = self.start_patch("transaction.on_commit")

        # Configure successful default database responses.
        self.mock_story.objects.get.return_value = self.story

        self.mock_story.objects.select_for_update.return_value.get.return_value = (
            self.locked_story
        )

        self.mock_revision.objects.get.return_value = (
            self.previous_revision
        )

        # Simulate the previous revision's associated article IDs.
        self.mock_revision_article.objects.filter.return_value.values_list.return_value = [
            10, 20
        ]

        self.mock_generate.return_value = self.generated
        self.mock_create_revision.return_value = self.new_revision

        # Mock article framing classification to avoid real
        # database queries and external AI requests.
        bias_patcher = patch(
            "stories.services.story_manager.get_or_classify_article_bias",
            return_value=self.bias_result,
        )

        self.mock_classify_bias = bias_patcher.start()
        self.addCleanup(bias_patcher.stop)

    def assert_no_revision_writes(self):
        # Shared assertions for unsuccessful generation attempts.
        self.mock_create_revision.assert_not_called()
        self.mock_link_article.assert_not_called()
        self.mock_on_commit.assert_not_called()
        self.mock_cleanup.assert_not_called()
        self.story.save.assert_not_called()
        self.locked_story.save.assert_not_called()

    def test_generate_revision(self):
        """Generate a new revision of an existing story"""

        user = MagicMock(is_authenticated=True)
        result = generate_and_save_revision(1, self.articles, created_by_user=user)

        # Verify that the existing story and revision were retrieved.
        self.mock_story.objects.get.assert_called_once_with(
            storyid=1
        )

        self.mock_revision.objects.get.assert_called_once_with(
            storyid_id=1,
            revisionnum=1,
        )

        # Verify that Gemini received the new article texts
        # and the previous revision's content.
        self.mock_generate.assert_called_once_with(
            [
                "Updated article content.",
                "Additional article content.",
            ],
            previous_headline="Original headline",
            previous_summary="Original summary.",
        )

        # Verify that a transaction was opened and the story locked.
        self.mock_atomic.assert_called_once_with()

        self.mock_story.objects.select_for_update.assert_called_once_with()

        self.mock_story.objects.select_for_update.return_value.get.assert_called_once_with(
            storyid=1
        )

        # Verify that the previous revision's article IDs were retrieved.
        self.mock_revision_article.objects.filter.assert_called_once_with(
            storyid=self.locked_story,
            revisionnum=1,
        )

        self.mock_revision_article.objects.filter.return_value.values_list.assert_called_once_with(
            "articleid_id",
            flat=True,
        )

        # Verify that Gemini's output was saved using the locked story.
        self.mock_create_revision.assert_called_once_with(
            self.locked_story,
            headline="Updated headline",
            summary="Updated neutral summary.",
            created_by_user=user,
            generation_model="test-model",
        )

        # Verify that both updated source articles were linked.
        self.assertEqual(
            self.mock_link_article.call_args_list,
            [
                call(
                    self.locked_story,
                    self.new_revision,
                    self.classified_articles[0],
                ),
                call(
                    self.locked_story,
                    self.new_revision,
                    self.classified_articles[1],
                ),
            ],
        )

        # Cleanup should be scheduled rather than executed immediately.
        self.mock_on_commit.assert_called_once()
        self.mock_cleanup.assert_not_called()

        self.assertIs(result, self.new_revision)

    def test_generate_revision_preserve_publication(self):
        """Preserve existing publication during revision generation"""

        # Simulate a story whose first revision is published.
        self.story.status = "Published"
        self.story.publishedrevisionnum = 1

        self.locked_story.status = "Published"
        self.locked_story.publishedrevisionnum = 1

        self.previous_revision.status = "Published"

        result = generate_and_save_revision(1, self.articles)

        # Verify that the orchestration function does not modify
        # the existing publication status or published pointer.
        self.assertEqual(self.locked_story.status, "Published")
        self.assertEqual(self.locked_story.publishedrevisionnum, 1)

        self.assertEqual(self.previous_revision.status, "Published")
        self.previous_revision.save.assert_not_called()

        self.locked_story.save.assert_not_called()

        self.mock_create_revision.assert_called_once_with(
            self.locked_story,
            headline="Updated headline",
            summary="Updated neutral summary.",
            created_by_user=None,
            generation_model="test-model",
        )

        self.assertIs(result, self.new_revision)

    def test_generate_revision_nonexistent_story(self):
        """Handle revision generation for a nonexistent story"""

        self.mock_story.objects.get.side_effect = Story.DoesNotExist

        with self.assertRaises(Story.DoesNotExist):
            generate_and_save_revision(999, self.articles)

        self.mock_story.objects.get.assert_called_once_with(
            storyid=999
        )

        # Generation should stop before retrieving a revision.
        self.mock_revision.objects.get.assert_not_called()
        self.mock_generate.assert_not_called()
        self.mock_atomic.assert_not_called()

        self.assert_no_revision_writes()

    def test_generate_revision_archived_story(self):
        """Prevent revision generation for an archived story"""

        self.story.status = "Archived"
        self.story.publishedrevisionnum = 1

        with self.assertRaisesMessage(
            ValueError,
            "Archived stories must be restored before generating revisions.",
        ):
            generate_and_save_revision(1, self.articles)

        # Archived stories should be rejected before calling Gemini.
        self.mock_revision.objects.get.assert_not_called()
        self.mock_generate.assert_not_called()
        self.mock_atomic.assert_not_called()

        self.assert_no_revision_writes()

    def test_generate_revision_missing_previous_revision(self):
        """Prevent generation when the previous revision is missing"""

        self.mock_revision.objects.get.side_effect = (
            StoryRevision.DoesNotExist
        )

        with self.assertRaises(StoryRevision.DoesNotExist):
            generate_and_save_revision(1, self.articles)

        self.mock_revision.objects.get.assert_called_once_with(
            storyid_id=1,
            revisionnum=1,
        )

        # Gemini cannot generate an update without the previous revision.
        self.mock_generate.assert_not_called()
        self.mock_atomic.assert_not_called()

        self.assert_no_revision_writes()

    def test_revision_gemini_failure(self):
        """Prevent revision writes when Gemini generation fails"""

        self.mock_generate.side_effect = RuntimeError(
            "Gemini generation failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Gemini generation failed.",
        ):
            generate_and_save_revision(1, self.articles)

        self.mock_generate.assert_called_once()

        # No transaction or story lock should be requested.
        self.mock_atomic.assert_not_called()
        self.mock_story.objects.select_for_update.assert_not_called()

        self.assert_no_revision_writes()

    def test_story_archived_during_generation(self):
        """Prevent revision creation when a story is archived during generation"""

        # The initial story is eligible, but its locked state is archived.
        self.story.status = "Published"
        self.story.publishedrevisionnum = 1

        self.locked_story.status = "Archived"
        self.locked_story.publishedrevisionnum = 1

        with self.assertRaisesMessage(
            ValueError,
            "The story was archived during revision generation.",
        ):
            generate_and_save_revision(1, self.articles)

        # Gemini completed before the archived status was discovered.
        self.mock_generate.assert_called_once()
        self.mock_atomic.assert_called_once_with()
        self.mock_story.objects.select_for_update.assert_called_once_with()

        # No new revision should be created.
        self.mock_revision_article.objects.filter.assert_not_called()
        self.assert_no_revision_writes()

    def test_current_revision_changed_during_generation(self):
        """Prevent revision creation when the current revision changes"""

        # Simulate another administrator creating a revision
        # while Gemini is generating content.
        self.locked_story.currentrevisionnum = 2

        with self.assertRaisesMessage(
            ValueError,
            "The current revision changed during generation.",
        ):
            generate_and_save_revision(1, self.articles)

        self.mock_generate.assert_called_once()
        self.mock_atomic.assert_called_once_with()
        self.mock_story.objects.select_for_update.assert_called_once_with()

        # The newer revision must not be overwritten.
        self.assertEqual(self.locked_story.currentrevisionnum, 2)

        self.mock_revision_article.objects.filter.assert_not_called()
        self.assert_no_revision_writes()

    def test_generated_revision_creation_failure(self):
        """Stop generation when the new revision cannot be created"""

        self.mock_create_revision.side_effect = RuntimeError(
            "Revision creation failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Revision creation failed.",
        ):
            generate_and_save_revision(1, self.articles)

        self.mock_create_revision.assert_called_once()

        # No articles should be linked to a failed revision.
        self.mock_link_article.assert_not_called()
        self.mock_on_commit.assert_not_called()
        self.mock_cleanup.assert_not_called()

    def test_generated_revision_article_linking_failure(self):
        """Stop revision generation when article linking fails"""

        self.mock_link_article.side_effect = RuntimeError(
            "Article linking failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Article linking failed.",
        ):
            generate_and_save_revision(1, self.articles)

        self.mock_create_revision.assert_called_once()

        # Linking should stop after the first failure.
        self.mock_link_article.assert_called_once_with(
            self.locked_story,
            self.new_revision,
            self.classified_articles[0],
        )

        # Cleanup must not be scheduled after a failed operation.
        self.mock_on_commit.assert_not_called()
        self.mock_cleanup.assert_not_called()

    def test_revision_cleanup_callback(self):
        """Schedule cleanup using the previous revision's article IDs"""

        generate_and_save_revision(1, self.articles)

        self.mock_on_commit.assert_called_once()

        # Retrieve the callback passed to transaction.on_commit().
        callback = self.mock_on_commit.call_args.args[0]

        # Cleanup should not have executed yet.
        self.mock_cleanup.assert_not_called()

        # Manually execute the callback to simulate a successful commit.
        callback()

        # Only the previous revision's articles should be examined.
        self.mock_cleanup.assert_called_once_with([10, 20])

    def test_revision_generation_operation_order(self):
        """Story revision generation operation order"""

        # Track calls across the individual mocked components.
        operations = MagicMock()

        operations.attach_mock(
            self.mock_story.objects.get,
            "get_story",
        )
        operations.attach_mock(
            self.mock_revision.objects.get,
            "get_revision",
        )
        operations.attach_mock(
            self.mock_generate,
            "generate",
        )
        operations.attach_mock(
            self.mock_atomic,
            "atomic",
        )
        operations.attach_mock(
            self.mock_story.objects.select_for_update,
            "lock_story",
        )
        operations.attach_mock(
            self.mock_revision_article.objects.filter,
            "get_articles",
        )
        operations.attach_mock(
            self.mock_create_revision,
            "create_revision",
        )
        operations.attach_mock(
            self.mock_link_article,
            "link_article",
        )
        operations.attach_mock(
            self.mock_on_commit,
            "on_commit",
        )

        generate_and_save_revision(1, self.articles)

        # Retrieve the scheduled callback for the expected call sequence.
        callback = self.mock_on_commit.call_args.args[0]

        # Verify the complete operation sequence.
        self.assertEqual(
            operations.mock_calls,
            [
                call.get_story(storyid=1),
                call.get_revision(
                    storyid_id=1,
                    revisionnum=1,
                ),
                call.generate(
                    [
                        "Updated article content.",
                        "Additional article content.",
                    ],
                    previous_headline="Original headline",
                    previous_summary="Original summary.",
                ),
                call.atomic(),
                call.atomic().__enter__(),
                call.lock_story(),
                call.lock_story().get(storyid=1),
                call.get_articles(
                    storyid=self.locked_story,
                    revisionnum=1,
                ),
                call.get_articles().values_list(
                    "articleid_id",
                    flat=True,
                ),
                call.create_revision(
                    self.locked_story,
                    headline="Updated headline",
                    summary="Updated neutral summary.",
                    created_by_user=None,
                    generation_model="test-model",
                ),
                call.link_article(
                    self.locked_story,
                    self.new_revision,
                    self.classified_articles[0],
                ),
                call.link_article(
                    self.locked_story,
                    self.new_revision,
                    self.classified_articles[1],
                ),
                call.on_commit(callback),
                call.atomic().__exit__(None, None, None),
            ],
        )


class RejectedRevisionRegenerationTests(SimpleTestCase):
    """Rejected Revision Regeneration"""

    def start_patch(self, target):
        # Start a patch and automatically remove it after the test.
        patcher = patch(f"stories.services.story_manager.{target}")
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def setUp(self):
        # Create the initial story snapshot.
        self.story = MagicMock(spec=Story)
        self.story.pk = 1
        self.story.status = "Changes Needed"
        self.story.currentrevisionnum = 1
        self.story.publishedrevisionnum = None

        # Create the story snapshot retrieved after locking.
        self.locked_story = MagicMock(spec=Story)
        self.locked_story.pk = 1
        self.locked_story.status = "Changes Needed"
        self.locked_story.currentrevisionnum = 1
        self.locked_story.publishedrevisionnum = None

        # Create the original rejected revision.
        self.rejected_revision = MagicMock(spec=StoryRevision)
        self.rejected_revision.revisionnum = 1
        self.rejected_revision.status = "Rejected"
        self.rejected_revision.headline = "Original headline"
        self.rejected_revision.summary = "Original summary."
        self.rejected_revision.reviewfeedback = (
            "Use more neutral language."
        )

        # Create a separate revision snapshot retrieved after locking.
        self.current_revision = MagicMock(spec=StoryRevision)
        self.current_revision.revisionnum = 1
        self.current_revision.status = "Rejected"
        self.current_revision.reviewfeedback = (
            "Use more neutral language."
        )

        # Create the newly generated Draft revision.
        self.new_revision = MagicMock(spec=StoryRevision)
        self.new_revision.revisionnum = 2
        self.new_revision.status = "Draft"

        # Simulate the original source articles.
        self.articles = [
            {
                "title": "First Article",
                "link": "https://example.com/first",
                "text": "First article content.",
                "publisher_id": 1,
            },
            {
                "title": "Second Article",
                "link": "https://example.com/second",
                "text": "Second article content.",
                "publisher_id": 2,
            },
        ]

        # Expected article data when existing classifications are preserved.
        self.classified_articles = [
            {**article, "bias_result": None}
            for article in self.articles
        ]

        self.article_records = []
        self.article_links = []
        self.stored_texts = []

        # Create database record mocks from the source article data.
        for article_id, data in zip([10, 20], self.articles):
            article = MagicMock(spec=Article)
            article.pk = article_id
            article.title = data["title"]
            article.link = data["link"]
            article.publisherid_id = data["publisher_id"]

            stored_text = MagicMock(spec=ArticleText)
            stored_text.text = data["text"]

            article_link = MagicMock(spec=RevisionArticle)
            article_link.articleid = article

            self.article_records.append(article)
            self.article_links.append(article_link)
            self.stored_texts.append(stored_text)

        # Simulate Gemini's improved response.
        self.generated = {
            "headline": "Improved headline",
            "summary": "Improved neutral summary.",
            "generation_model": "test-model",
        }

        # Mock database models.
        self.mock_story = self.start_patch("Story")
        self.mock_revision = self.start_patch("StoryRevision")
        self.mock_revision_article = self.start_patch("RevisionArticle")
        self.mock_article_text = self.start_patch("ArticleText")

        # Mock generation and database-writing services.
        self.mock_generate = self.start_patch("generate_story")
        self.mock_create_revision = self.start_patch(
            "create_story_revision"
        )
        self.mock_link_article = self.start_patch(
            "link_revision_article"
        )
        self.mock_cleanup = self.start_patch(
            "cleanup_unused_article_text"
        )

        # Mock transaction operations.
        self.mock_atomic = self.start_patch("transaction.atomic")
        self.mock_on_commit = self.start_patch("transaction.on_commit")

        # Configure the initial and locked story lookups.
        self.mock_story.objects.get.return_value = self.story

        self.mock_story.objects.select_for_update.return_value.get.return_value = (
            self.locked_story
        )

        # Return different revision snapshots for the two lookups.
        self.mock_revision.objects.get.side_effect = [
            self.rejected_revision,
            self.current_revision,
        ]

        # Configure retrieval of the original article relationships.
        self.mock_revision_article.objects.filter.return_value.select_related.return_value.order_by.return_value = (
            self.article_links
        )

        # Configure retrieval of article IDs for deferred cleanup.
        self.mock_revision_article.objects.filter.return_value.values_list.return_value = [
            10, 20
        ]

        # Return the stored text for each original article.
        self.mock_article_text.objects.get.side_effect = (
            self.stored_texts
        )

        self.mock_generate.return_value = self.generated
        self.mock_create_revision.return_value = self.new_revision

        # Mock article framing classification to preserve existing
        # classifications and avoid database queries and AI requests.
        self.mock_classify_bias = self.start_patch(
            "get_or_classify_article_bias"
        )
        self.mock_classify_bias.return_value = None

    def assert_no_regeneration_writes(self):
        # Shared assertions for unsuccessful regeneration attempts.
        self.mock_create_revision.assert_not_called()
        self.mock_link_article.assert_not_called()
        self.mock_on_commit.assert_not_called()
        self.mock_cleanup.assert_not_called()

        self.story.save.assert_not_called()
        self.locked_story.save.assert_not_called()
        self.rejected_revision.save.assert_not_called()
        self.current_revision.save.assert_not_called()

    def assert_no_generation(self):
        # Verify that regeneration stopped before calling Gemini.
        self.mock_generate.assert_not_called()
        self.mock_atomic.assert_not_called()
        self.mock_story.objects.select_for_update.assert_not_called()

        self.assert_no_regeneration_writes()

    def test_regenerate_unpublished_story(self):
        """Regenerate a rejected unpublished story"""

        user = MagicMock(is_authenticated=True)
        result = regenerate_rejected_revision(1, 1, created_by_user=user)

        # Verify that the story was initially retrieved.
        self.mock_story.objects.get.assert_called_once_with(
            storyid=1
        )

        # Verify that the rejected revision was retrieved twice:
        # initially and again after locking the story.
        self.assertEqual(
            self.mock_revision.objects.get.call_args_list,
            [
                call(storyid_id=1, revisionnum=1),
                call(storyid_id=1, revisionnum=1),
            ],
        )

        # Verify that the original article relationships were retrieved.
        self.assertEqual(
            self.mock_revision_article.objects.filter.call_args_list,
            [
                call(storyid=self.story, revisionnum=1),
                call(storyid=self.locked_story, revisionnum=1),
            ],
        )

        self.mock_revision_article.objects.filter.return_value.select_related.assert_called_once_with(
            "articleid",
            "articleid__publisherid",
        )

        self.mock_revision_article.objects.filter.return_value.select_related.return_value.order_by.assert_called_once_with(
            "articleid_id"
        )

        # Verify that the original stored article text was retrieved.
        self.assertEqual(
            self.mock_article_text.objects.get.call_args_list,
            [
                call(articleid=self.article_records[0]),
                call(articleid=self.article_records[1]),
            ],
        )

        # Verify that Gemini received the original source text,
        # rejected content, and editorial feedback.
        self.mock_generate.assert_called_once_with(
            [
                "First article content.",
                "Second article content.",
            ],
            previous_headline="Original headline",
            previous_summary="Original summary.",
            review_feedback="Use more neutral language.",
        )

        # Verify that the story was locked before saving.
        self.mock_atomic.assert_called_once_with()
        self.mock_story.objects.select_for_update.assert_called_once_with()

        self.mock_story.objects.select_for_update.return_value.get.assert_called_once_with(
            storyid=1
        )

        # Verify that Gemini's improved content was saved.
        self.mock_create_revision.assert_called_once_with(
            self.locked_story,
            headline="Improved headline",
            summary="Improved neutral summary.",
            created_by_user=user,
            generation_model="test-model",
        )

        # Verify that the original articles were linked to the new revision.
        self.assertEqual(
            self.mock_link_article.call_args_list,
            [
                call(
                    self.locked_story,
                    self.new_revision,
                    self.classified_articles[0],
                ),
                call(
                    self.locked_story,
                    self.new_revision,
                    self.classified_articles[1],
                ),
            ],
        )

        # Unpublished stories return to Draft after regeneration.
        self.assertEqual(self.locked_story.status, "Draft")
        self.assertIsNone(self.locked_story.publishedrevisionnum)

        self.locked_story.save.assert_called_once_with(
            update_fields=["status"]
        )

        # Verify that the rejected revision was preserved.
        self.assertEqual(self.rejected_revision.status, "Rejected")
        self.assertEqual(
            self.rejected_revision.reviewfeedback,
            "Use more neutral language.",
        )

        self.rejected_revision.save.assert_not_called()
        self.current_revision.save.assert_not_called()

        # Cleanup should be scheduled but not executed immediately.
        self.mock_on_commit.assert_called_once()
        self.mock_cleanup.assert_not_called()

        self.assertIs(result, self.new_revision)

    def test_regenerate_published_story(self):
        """Preserve publication when regenerating a rejected revision"""

        # Simulate a published story with a newer rejected revision.
        self.story.status = "Published"
        self.story.publishedrevisionnum = 1
        self.story.currentrevisionnum = 2

        self.locked_story.status = "Published"
        self.locked_story.publishedrevisionnum = 1
        self.locked_story.currentrevisionnum = 2

        self.rejected_revision.revisionnum = 2
        self.current_revision.revisionnum = 2
        self.new_revision.revisionnum = 3

        result = regenerate_rejected_revision(1, 2)

        # Verify that the existing publication remains unchanged.
        self.assertEqual(self.locked_story.status, "Published")
        self.assertEqual(self.locked_story.publishedrevisionnum, 1)

        # No story status update is required.
        self.locked_story.save.assert_not_called()

        self.mock_create_revision.assert_called_once_with(
            self.locked_story,
            headline="Improved headline",
            summary="Improved neutral summary.",
            created_by_user=None,
            generation_model="test-model",
        )

        # Verify that the rejected revision remains unchanged.
        self.assertEqual(self.rejected_revision.status, "Rejected")
        self.rejected_revision.save.assert_not_called()
        self.current_revision.save.assert_not_called()

        self.assertEqual(self.mock_link_article.call_count, 2)
        self.mock_on_commit.assert_called_once()

        self.assertIs(result, self.new_revision)

    def test_regenerate_nonexistent_story(self):
        """Handle regeneration of a nonexistent story"""

        self.mock_story.objects.get.side_effect = Story.DoesNotExist

        with self.assertRaises(Story.DoesNotExist):
            regenerate_rejected_revision(999, 1)

        self.mock_story.objects.get.assert_called_once_with(
            storyid=999
        )

        self.mock_revision.objects.get.assert_not_called()

        self.assert_no_generation()

    def test_regenerate_archived_story(self):
        """Prevent regeneration of an archived story"""

        self.story.status = "Archived"
        self.story.publishedrevisionnum = 1

        with self.assertRaisesMessage(
            ValueError,
            "Archived stories must be restored before regenerating revisions.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_revision.objects.get.assert_not_called()

        self.assert_no_generation()

    def test_regenerate_invalid_expected_revision(self):
        """Prevent regeneration with an invalid expected revision"""

        # Test both stale and missing revision numbers.
        for expected_revision in [0, 2, None]:
            with self.subTest(expected_revision=expected_revision):

                with self.assertRaisesMessage(
                    ValueError,
                    "The current revision has changed. Please review it again.",
                ):
                    regenerate_rejected_revision(
                        1,
                        expected_revision,
                    )

                # Validation must occur before retrieving the revision.
                self.mock_revision.objects.get.assert_not_called()

                self.assert_no_generation()

    def test_regenerate_missing_revision(self):
        """Prevent regeneration when the current revision is missing"""

        self.mock_revision.objects.get.side_effect = (
            StoryRevision.DoesNotExist
        )

        with self.assertRaises(StoryRevision.DoesNotExist):
            regenerate_rejected_revision(1, 1)

        self.mock_revision_article.objects.filter.assert_not_called()

        self.assert_no_generation()

    def test_regenerate_non_rejected_revision(self):
        """Prevent regeneration of non-Rejected revisions"""

        for status in ["Draft", "Published"]:
            with self.subTest(status=status):

                self.rejected_revision.status = status

                # Reset the lookup response for each scenario.
                self.mock_revision.objects.get.side_effect = None
                self.mock_revision.objects.get.return_value = (
                    self.rejected_revision
                )

                with self.assertRaisesMessage(
                    ValueError,
                    "Only rejected revisions can be regenerated.",
                ):
                    regenerate_rejected_revision(1, 1)

                self.mock_revision_article.objects.filter.assert_not_called()

                self.assert_no_generation()

    def test_regenerate_missing_feedback(self):
        """Prevent regeneration without review feedback"""

        for feedback in [None, ""]:
            with self.subTest(feedback=feedback):

                self.rejected_revision.reviewfeedback = feedback

                self.mock_revision.objects.get.side_effect = None
                self.mock_revision.objects.get.return_value = (
                    self.rejected_revision
                )

                with self.assertRaisesMessage(
                    ValueError,
                    "The rejected revision has no review feedback.",
                ):
                    regenerate_rejected_revision(1, 1)

                self.mock_revision_article.objects.filter.assert_not_called()

                self.assert_no_generation()

    def test_regenerate_missing_source_articles(self):
        """Prevent regeneration without source articles"""

        # Simulate a rejected revision with no article relationships.
        self.mock_revision_article.objects.filter.return_value.select_related.return_value.order_by.return_value = []

        with self.assertRaisesMessage(
            ValueError,
            "No source articles found for regeneration.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_article_text.objects.get.assert_not_called()

        self.assert_no_generation()

    def test_regenerate_missing_article_text(self):
        """Prevent regeneration when stored article text is missing"""

        # Simulate the first article's stored text being unavailable.
        self.mock_article_text.objects.get.side_effect = (
            ArticleText.DoesNotExist
        )

        with self.assertRaises(ArticleText.DoesNotExist):
            regenerate_rejected_revision(1, 1)

        self.mock_article_text.objects.get.assert_called_once_with(
            articleid=self.article_records[0]
        )

        self.assert_no_generation()

    def test_regeneration_gemini_failure(self):
        """Prevent regeneration writes when Gemini fails"""

        self.mock_generate.side_effect = RuntimeError(
            "Gemini generation failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Gemini generation failed.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_generate.assert_called_once()
        self.mock_atomic.assert_not_called()
        self.mock_story.objects.select_for_update.assert_not_called()

        self.assert_no_regeneration_writes()

    def test_story_archived_during_regeneration(self):
        """Prevent regeneration when the story becomes archived"""

        self.story.status = "Published"
        self.story.publishedrevisionnum = 1

        self.locked_story.status = "Archived"
        self.locked_story.publishedrevisionnum = 1

        with self.assertRaisesMessage(
            ValueError,
            "The story was archived during revision regeneration.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_generate.assert_called_once()
        self.mock_atomic.assert_called_once_with()
        self.mock_story.objects.select_for_update.assert_called_once_with()

        # The second revision lookup should not occur.
        self.mock_revision.objects.get.assert_called_once()

        self.assert_no_regeneration_writes()

    def test_current_revision_changed_during_regeneration(self):
        """Prevent regeneration when the current revision changes"""

        # Simulate another administrator creating a newer revision.
        self.locked_story.currentrevisionnum = 2

        with self.assertRaisesMessage(
            ValueError,
            "The current revision changed during regeneration.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_generate.assert_called_once()
        self.mock_story.objects.select_for_update.assert_called_once_with()

        self.assertEqual(self.locked_story.currentrevisionnum, 2)
        self.mock_revision.objects.get.assert_called_once()

        self.assert_no_regeneration_writes()

    def test_revision_status_changed_during_regeneration(self):
        """Prevent regeneration when the revision status changes"""

        # Simulate the revision becoming ineligible during generation.
        self.current_revision.status = "Published"

        with self.assertRaisesMessage(
            ValueError,
            "The revision status changed during regeneration.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_generate.assert_called_once()
        self.mock_story.objects.select_for_update.assert_called_once_with()

        # Verify that the latest revision state was retrieved.
        self.assertEqual(
            self.mock_revision.objects.get.call_count,
            2,
        )

        self.assert_no_regeneration_writes()

    def test_feedback_changed_during_regeneration(self):
        """Prevent regeneration using outdated review feedback"""

        # Simulate another administrator updating the feedback
        # while Gemini is generating the replacement content.
        self.current_revision.reviewfeedback = (
            "Include more diverse sources."
        )

        with self.assertRaisesMessage(
            ValueError,
            "Review feedback changed during regeneration. Please try again.",
        ):
            regenerate_rejected_revision(1, 1)

        # Verify that Gemini originally received the old feedback.
        self.mock_generate.assert_called_once_with(
            [
                "First article content.",
                "Second article content.",
            ],
            previous_headline="Original headline",
            previous_summary="Original summary.",
            review_feedback="Use more neutral language.",
        )

        # Verify that the updated feedback was not overwritten.
        self.assertEqual(
            self.current_revision.reviewfeedback,
            "Include more diverse sources.",
        )

        self.assertEqual(
            self.mock_revision.objects.get.call_count,
            2,
        )

        self.assert_no_regeneration_writes()

    def test_regenerated_revision_creation_failure(self):
        """Stop regeneration when revision creation fails"""

        self.mock_create_revision.side_effect = RuntimeError(
            "Revision creation failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Revision creation failed.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_create_revision.assert_called_once()

        # No article links, status changes, or cleanup should occur.
        self.mock_link_article.assert_not_called()
        self.locked_story.save.assert_not_called()
        self.mock_on_commit.assert_not_called()
        self.mock_cleanup.assert_not_called()

        self.assertEqual(
            self.locked_story.status,
            "Changes Needed",
        )

    def test_regenerated_revision_article_linking_failure(self):
        """Stop regeneration when article linking fails"""

        self.mock_link_article.side_effect = RuntimeError(
            "Article linking failed."
        )

        with self.assertRaisesMessage(
            RuntimeError,
            "Article linking failed.",
        ):
            regenerate_rejected_revision(1, 1)

        self.mock_create_revision.assert_called_once()

        # Linking should stop after the first failure.
        self.mock_link_article.assert_called_once_with(
            self.locked_story,
            self.new_revision,
            self.classified_articles[0],
        )

        # The story must not return to Draft after failed linking.
        self.assertEqual(
            self.locked_story.status,
            "Changes Needed",
        )

        self.locked_story.save.assert_not_called()
        self.mock_on_commit.assert_not_called()
        self.mock_cleanup.assert_not_called()

    def test_regeneration_cleanup_callback(self):
        """Schedule cleanup using the rejected revision's article IDs"""

        regenerate_rejected_revision(1, 1)

        # Verify that the correct article IDs were retrieved.
        self.mock_revision_article.objects.filter.return_value.values_list.assert_called_once_with(
            "articleid_id",
            flat=True,
        )

        self.mock_on_commit.assert_called_once()
        self.mock_cleanup.assert_not_called()

        # Retrieve and manually execute the deferred callback.
        callback = self.mock_on_commit.call_args.args[0]
        callback()

        # Only articles from the rejected revision should be checked.
        self.mock_cleanup.assert_called_once_with([10, 20])

class ArticleBiasClassificationTests(SimpleTestCase):
    """Article Bias Classification and Reclassification"""

    def setUp(self):
        # Define sample article data.
        self.article_data = {
            "title": "Council approves proposal",
            "text": "The council approved the proposal.",
            "link": "https://example.com/article",
            "publisher_id": 1,
        }

        # Simulate an existing article and classification result.
        self.article = MagicMock()

        self.bias_result = ClassifiedArticleBias(
            classification_model="test-decision-model",
            label="Center",
            confidence=0.85,
            is_political=True,
        )

        # Mock article lookup to prevent database queries.
        lookup_patch = patch(
            "stories.services.story_manager.find_existing_article"
        )
        self.mock_lookup = lookup_patch.start()
        self.addCleanup(lookup_patch.stop)

        # Mock classification to prevent Gemini API requests.
        classifier_patch = patch(
            "stories.services.story_manager.classify_article"
        )
        self.mock_classify = classifier_patch.start()
        self.addCleanup(classifier_patch.stop)

        self.mock_classify.return_value = self.bias_result

    def test_classify_new_article(self):
        """Automatically classify a new article"""

        # Simulate an article that does not exist in the database.
        self.mock_lookup.return_value = None

        result = get_or_classify_article_bias(self.article_data)

        # Verify that the article text is used for lookup.
        self.mock_lookup.assert_called_once_with(
            self.article_data["text"]
        )

        # Verify that the new article is classified without feedback.
        self.mock_classify.assert_called_once_with(
            title=self.article_data["title"],
            text=self.article_data["text"],
            feedback=None,
        )

        self.assertEqual(result, self.bias_result)

    def test_classify_existing_unrated_article(self):
        """Automatically classify an existing unrated article"""

        # Test both missing and empty classification labels.
        self.mock_lookup.return_value = self.article

        for label in [None, ""]:
            with self.subTest(label=label):
                self.article.biascategory = label
                self.mock_classify.reset_mock()

                result = get_or_classify_article_bias(
                    self.article_data
                )

                # Verify that an existing article without a
                # classification is automatically classified.
                self.mock_classify.assert_called_once_with(
                    title=self.article_data["title"],
                    text=self.article_data["text"],
                    feedback=None,
                )

                self.assertEqual(result, self.bias_result)

    def test_preserve_existing_classification(self):
        """Preserve existing article classifications"""

        self.mock_lookup.return_value = self.article

        # Include Unclear because it is a valid existing classification.
        for label in ["Center", "Lean left", "Neutral", "Unclear"]:
            with self.subTest(label=label):
                self.article.biascategory = label

                result = get_or_classify_article_bias(
                    self.article_data
                )

                # Verify that no replacement classification is returned.
                self.assertIsNone(result)

        # Verify that no unnecessary API requests are made.
        self.mock_classify.assert_not_called()

    def test_reclassify_existing_article(self):
        """Reclassify an existing article when explicitly requested"""

        # Simulate an article with an existing classification.
        self.article.biascategory = "Lean left"
        self.mock_lookup.return_value = self.article

        result = get_or_classify_article_bias(
            self.article_data,
            reclassify=True,
        )

        # Verify that the existing classification does not
        # prevent an explicitly requested reclassification.
        self.mock_classify.assert_called_once_with(
            title=self.article_data["title"],
            text=self.article_data["text"],
            feedback=None,
        )

        self.assertEqual(result, self.bias_result)

    def test_reclassify_with_feedback(self):
        """Forward administrator feedback during reclassification"""

        # Simulate an article with an existing classification.
        self.article.biascategory = "Lean left"
        self.mock_lookup.return_value = self.article

        feedback = "Distinguish quoted opinions from article framing."

        result = get_or_classify_article_bias(
            self.article_data,
            reclassify=True,
            feedback=feedback,
        )

        # Verify that administrator feedback is forwarded
        # to the classifier when reclassification is requested.
        self.mock_classify.assert_called_once_with(
            title=self.article_data["title"],
            text=self.article_data["text"],
            feedback=feedback,
        )

        self.assertEqual(result, self.bias_result)

    def test_ignore_feedback_without_reclassification(self):
        """Ignore feedback when reclassification is not requested"""

        # Simulate a new article with unnecessary feedback.
        self.mock_lookup.return_value = None

        result = get_or_classify_article_bias(
            self.article_data,
            reclassify=False,
            feedback="Reevaluate the article framing.",
        )

        # Verify that feedback is not forwarded during
        # ordinary automatic classification.
        self.mock_classify.assert_called_once_with(
            title=self.article_data["title"],
            text=self.article_data["text"],
            feedback=None,
        )

        self.assertEqual(result, self.bias_result)

    def test_classification_failure(self):
        """Handle classification failures without interrupting generation"""

        # Simulate a new article and an unsuccessful API request.
        self.mock_lookup.return_value = None
        self.mock_classify.side_effect = RuntimeError(
            "API unavailable"
        )

        # Capture the warning generated by the classification helper.
        with self.assertLogs(
            "stories.services.story_manager",
            level="WARNING",
        ) as logs:
            result = get_or_classify_article_bias(
                self.article_data
            )

        # Verify that classification failure returns None
        # instead of propagating the exception.
        self.assertIsNone(result)

        # Verify that the classification failure is logged.
        self.assertIn(
            "Article bias classification failed (RuntimeError).",
            logs.output[0],
        )

class ArticleBiasPersistenceTests(SimpleTestCase):
    """Article Bias Classification Persistence"""

    def start_patch(self, target):
        # Mock dependencies and automatically remove patches
        # after each test.
        patcher = patch(
            f"stories.services.story_manager.{target}"
        )
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def setUp(self):
        # Simulate the story, revision, publisher, and article.
        self.story = MagicMock()
        self.revision = MagicMock()
        self.revision.revisionnum = 1
        self.publisher = MagicMock()
        self.article = MagicMock()
        self.link = MagicMock()

        self.revision.created_by_user = MagicMock(is_authenticated=True)
        self.original_creator = self.article.added_by_user = MagicMock()
        self.original_classifier = self.article.classified_by_user = MagicMock()

        # Define a new classification result.
        self.bias_result = ClassifiedArticleBias(
            classification_model="test-decision-model",
            label="Center",
            confidence=0.85,
            is_political=True,
        )

        # Define sample article data with classification results.
        self.article_data = {
            "title": "Council approves proposal",
            "link": "https://example.com/article",
            "text": "The council approved the proposal.",
            "publisher_id": 1,
            "bias_result": self.bias_result,
        }

        # Mock database operations to avoid accessing PostgreSQL.
        self.mock_publisher = self.start_patch("Publisher")
        self.mock_article = self.start_patch("Article")
        self.mock_article_text = self.start_patch("ArticleText")
        self.mock_revision_article = self.start_patch("RevisionArticle")

        self.mock_get_article = self.start_patch(
            "get_or_create_article"
        )

        # Configure publisher retrieval and article lookup.
        self.mock_publisher.objects.get.return_value = self.publisher
        self.mock_get_article.return_value = self.article

        # Simulate retrieving the locked Article record.
        self.mock_article.objects.select_for_update.return_value.get.return_value = (
            self.article
        )

        # Simulate creating the article-revision relationship.
        self.mock_revision_article.objects.get_or_create.return_value = (
            self.link,
            True,
        )

    def test_save_new_classification(self):
        """Save classification results for an unrated article"""

        # Simulate an article without an existing classification.
        self.article.biascategory = None

        result = link_revision_article(
            self.story,
            self.revision,
            self.article_data,
        )

        # Verify that all classification metadata is assigned.
        self.assertEqual(self.article.biascategory, "Center")
        self.assertEqual(self.article.biasconfidence, 0.85)
        self.assertTrue(self.article.ispolitical)
        self.assertEqual(
            self.article.biassource,
            "test-decision-model",
        )
        self.assertIs(self.article.classified_by_user, self.revision.created_by_user)
        self.assertIs(self.article.added_by_user, self.original_creator)
        self.assertIsNone(self.article.biasjustification)

        # Verify that only classification-related fields are saved.
        self.article.save.assert_called_once_with(
            update_fields=[
                "biascategory",
                "biasconfidence",
                "ispolitical",
                "biassource",
                "classified_by_user",
                "biasjustification",
            ]
        )

        # Verify that the article-revision relationship is returned.
        self.assertEqual(result, self.link)

    def test_preserve_existing_classification(self):
        """Preserve stored classification without reclassification"""

        # Simulate an article with existing classification metadata.
        self.article.biascategory = "Lean left"
        self.article.biasconfidence = 0.75
        self.article.ispolitical = True
        self.article.biassource = "Manual"
        self.article.biasjustification = "Editorial assessment"

        link_revision_article(
            self.story,
            self.revision,
            self.article_data,
        )

        # Verify that the existing classification remains unchanged
        # even when a new classification result is supplied.
        self.assertEqual(self.article.biascategory, "Lean left")
        self.assertEqual(self.article.biasconfidence, 0.75)
        self.assertTrue(self.article.ispolitical)
        self.assertEqual(self.article.biassource, "Manual")
        self.assertIs(self.article.classified_by_user, self.original_classifier)
        self.assertIs(self.article.added_by_user, self.original_creator)
        self.assertEqual(
            self.article.biasjustification,
            "Editorial assessment",
        )

        # Verify that no classification update is saved.
        self.article.save.assert_not_called()

    def test_save_reclassification(self):
        """Replace classification when reclassification is requested"""

        # Simulate an article with an existing classification.
        self.article.biascategory = "Lean left"
        self.article.biasconfidence = 0.75
        self.article.ispolitical = True
        self.article.biassource = "Manual"
        self.article.biasjustification = "Editorial assessment"

        # Explicitly request reclassification.
        self.article_data["reclassify"] = True

        link_revision_article(
            self.story,
            self.revision,
            self.article_data,
        )

        # Verify that the previous classification is replaced
        # with the newly generated classification metadata.
        self.assertEqual(self.article.biascategory, "Center")
        self.assertEqual(self.article.biasconfidence, 0.85)
        self.assertTrue(self.article.ispolitical)
        self.assertEqual(
            self.article.biassource,
            "test-decision-model",
        )
        self.assertIs(self.article.classified_by_user, self.revision.created_by_user)
        self.assertIs(self.article.added_by_user, self.original_creator)

        # Verify that outdated classification justification is removed.
        self.assertIsNone(self.article.biasjustification)

        # Verify that the updated classification is saved.
        self.article.save.assert_called_once_with(
            update_fields=[
                "biascategory",
                "biasconfidence",
                "ispolitical",
                "biassource",
                "classified_by_user",
                "biasjustification",
            ]
        )

    def test_automated_reclassification_clears_previous_classifier(self):
        self.article_data["reclassify"] = True
        self.article.biascategory = "Right"
        for user in (None, MagicMock(is_authenticated=False)):
            with self.subTest(user=user):
                self.article.classified_by_user = self.original_classifier
                self.revision.created_by_user = user
                link_revision_article(self.story, self.revision, self.article_data)
                self.assertIsNone(self.article.classified_by_user)
                self.assertEqual(self.article.biassource, "test-decision-model")
                self.assertIs(self.article.added_by_user, self.original_creator)

    def test_failed_reclassification_preserves_attribution(self):
        self.article.biascategory = "Neutral"
        self.article.biassource = "previous-model"
        self.article_data["reclassify"] = True
        self.start_patch("find_existing_article").return_value = self.article
        self.start_patch("classify_article").side_effect = RuntimeError("API unavailable")
        with self.assertLogs("stories.services.story_manager", level="WARNING"):
            self.article_data["bias_result"] = get_or_classify_article_bias(
                self.article_data, reclassify=True
            )

        link_revision_article(self.story, self.revision, self.article_data)
        self.article.save.assert_not_called()
        self.assertEqual(self.article.biascategory, "Neutral")
        self.assertEqual(self.article.biassource, "previous-model")
        self.assertIs(self.article.classified_by_user, self.original_classifier)
        self.assertIs(self.article.added_by_user, self.original_creator)

    def test_missing_classification_result(self):
        """Continue article linking without classification results"""

        # Simulate an unsuccessful classification attempt.
        self.article.biascategory = None
        self.article_data["bias_result"] = None

        result = link_revision_article(
            self.story,
            self.revision,
            self.article_data,
        )

        # Verify that no classification is saved.
        self.assertIsNone(self.article.biascategory)
        self.article.save.assert_not_called()

        # Verify that article text is still retained.
        self.mock_article_text.objects.update_or_create.assert_called_once_with(
            articleid=self.article,
            defaults={"text": self.article_data["text"]},
        )

        # Verify that the article is still linked to the revision.
        self.mock_revision_article.objects.get_or_create.assert_called_once_with(
            articleid=self.article,
            storyid=self.story,
            revisionnum=self.revision.revisionnum,
        )

        self.assertEqual(result, self.link)
