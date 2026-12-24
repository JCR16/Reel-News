# Source Attribution
# Reel News team: Tests article normalization, hashing, and deduplication.
# Test framework: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import hashlib
from unittest.mock import MagicMock, patch, call
from django.test import SimpleTestCase

from stories.models import Article, Publisher
from stories.services.article_manager import (
    normalize_article,
    hash_article_legacy_v0,
    hash_article_legacy_v1,
    hash_article_v2,
    find_existing_article,
    get_or_create_article,
)

class ArticleNormalizationTests(SimpleTestCase):
    """Article Text Normalization"""

    def test_normalize_whitespace(self):
        """Normalize whitespace, tabs, and line breaks"""

        # Simulate inconsistent spacing when copying article text.
        text = "  First paragraph.\n\nSecond\tparagraph.  "

        # Verify that whitespace is reduced to single spaces
        # and leading and trailing whitespace is removed.
        self.assertEqual(
            normalize_article(text),
            "First paragraph. Second paragraph.",
        )

    def test_normalize_html_entities(self):
        """Decode HTML character entities"""

        # Simulate encoded characters found in scraped article text.
        text = "News &amp; media&nbsp;coverage."

        # Verify that HTML entities are converted to their
        # corresponding characters.
        self.assertEqual(
            normalize_article(text),
            "News & media coverage.",
        )

    def test_normalize_unicode(self):
        """Normalize equivalent Unicode representations"""

        # Verify that composed and decomposed Unicode characters
        # produce identical normalized text.
        self.assertEqual(
            normalize_article("Cafe\u0301"),
            normalize_article("Café"),
        )

    def test_normalize_quotation_marks(self):
        """Normalize quotation marks and apostrophes"""

        # Simulate curly quotation marks and apostrophes
        # commonly found in published news articles.
        text = "“It’s a news story,” she said."

        # Verify that curly quotation marks and apostrophes
        # are converted to their straight equivalents.
        self.assertEqual(
            normalize_article(text),
            '"It\'s a news story," she said.',
        )

    def test_remove_invisible_characters(self):
        """Remove invisible formatting characters"""

        # Include a byte order mark and a zero-width space
        # to simulate hidden formatting characters.
        text = "\ufeffNews\u200b article."

        # Verify that invisible characters are removed
        # without altering the visible article content.
        self.assertEqual(
            normalize_article(text),
            "News article.",
        )

    def test_preserve_article_content(self):
        """Preserve article content during normalization"""

        text = "The council approved the proposal."

        # Verify that article text without formatting issues
        # remains unchanged after normalization.
        self.assertEqual(
            normalize_article(text),
            text,
        )

    def test_normalize_empty_text(self):
        """Handle empty and whitespace-only article text"""

        # Test empty strings and different combinations
        # of whitespace as edge cases.
        for text in ["", "   ", "\n\t\r\n"]:
            with self.subTest(text=text):

                # Verify that each input produces an empty string.
                self.assertEqual(
                    normalize_article(text),
                    "",
                )

class ArticleHashingTests(SimpleTestCase):
    """Article Hashing and Backward Compatibility"""

    def test_legacy_v0_hash(self):
        """Preserve original unnormalized hashing behavior"""

        text = "First paragraph.\nSecond paragraph."

        # Generate the expected hash directly from the original text
        # without applying any normalization.
        expected_hash = hashlib.sha256(
            text.encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            hash_article_legacy_v0(text),
            expected_hash,
        )

    def test_legacy_v1_hash(self):
        """Preserve legacy CRLF hashing behavior"""

        # Generate the expected hash using CRLF newline characters.
        expected_text = "First paragraph.\r\nSecond paragraph."
        expected_hash = hashlib.sha256(
            expected_text.encode("utf-8")
        ).hexdigest()

        # Verify that different newline representations produce
        # the same legacy V1 hash.
        for newline in ["\n", "\r\n", "\r"]:
            with self.subTest(newline=newline):
                text = f"First paragraph.{newline}Second paragraph."

                self.assertEqual(
                    hash_article_legacy_v1(text),
                    expected_hash,
                )

    def test_v2_hash(self):
        """Generate a hash from normalized article text"""

        text = "  News\n\narticle.  "

        # Generate the expected hash from manually normalized text
        # to verify that normalization occurs before hashing.
        expected_hash = hashlib.sha256(
            "News article.".encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            hash_article_v2(text),
            expected_hash,
        )

    def test_v2_equivalent_articles(self):
        """Generate identical hashes for formatting variations"""

        # Define the original article text for comparison.
        original = 'The council said, "It\'s approved."'

        # Simulate formatting differences that may occur when
        # copying or scraping the same article from a website.
        variations = [
            "  The council said, “It’s approved.”  ",
            'The council said,\n\n"It\'s approved."',
            "The council said, &quot;It&apos;s approved.&quot;",
            '\ufeffThe council said, "It\'s approved."',
            'The council\u200b said, "It\'s approved."',
        ]

        # Verify that formatting differences do not affect
        # article identification through hashing.
        for text in variations:
            with self.subTest(text=text):
                self.assertEqual(
                    hash_article_v2(text),
                    hash_article_v2(original),
                )

    def test_v2_different_articles(self):
        """Generate different hashes for different article content"""

        # Verify that meaningful changes to article content
        # are not removed during normalization.
        self.assertNotEqual(
            hash_article_v2("The council approved the proposal."),
            hash_article_v2("The council rejected the proposal."),
        )

    def test_v2_hash_length(self):
        """Generate a valid SHA-256 hexadecimal digest"""

        result = hash_article_v2("Example article content.")

        # Verify that the generated hash contains exactly
        # 64 lowercase hexadecimal characters.
        self.assertEqual(len(result), 64)
        self.assertRegex(result, r"^[0-9a-f]{64}$")

class ArticleLookupTests(SimpleTestCase):
    """Article Lookup and Legacy Hash Compatibility"""

    def setUp(self):
        # Define sample article text containing a line break.
        self.text = "First paragraph.\nSecond paragraph."

        # Calculate hashes using all three hashing versions.
        self.hash_v0 = hash_article_legacy_v0(self.text)
        self.hash_v1 = hash_article_legacy_v1(self.text)
        self.hash_v2 = hash_article_v2(self.text)

        # Simulate an existing Article database record.
        self.article = MagicMock()

        # Mock database queries to avoid accessing PostgreSQL.
        self.mock_filter = patch(
            "stories.services.article_manager.Article.objects.filter"
        ).start()

        self.addCleanup(patch.stopall)

    def test_find_article_v2(self):
        """Find an article using the current normalized hash"""

        # Simulate a successful lookup using the V2 hash.
        self.mock_filter.return_value.first.return_value = self.article

        self.assertEqual(
            find_existing_article(self.text),
            self.article,
        )

        # Verify that legacy hashes are not checked
        # when the current hash successfully identifies an article.
        self.mock_filter.assert_called_once_with(hash=self.hash_v2)

    def test_find_article_legacy_v1(self):
        """Find an article using the legacy V1 hash"""

        # Simulate an unsuccessful V2 lookup followed
        # by a successful V1 lookup.
        self.mock_filter.return_value.first.side_effect = [
            None,
            self.article,
        ]

        self.assertEqual(
            find_existing_article(self.text),
            self.article,
        )

        # Verify that hashes are checked in the correct order.
        self.assertEqual(
            self.mock_filter.call_args_list,
            [
                call(hash=self.hash_v2),
                call(hash=self.hash_v1),
            ],
        )

    def test_find_article_legacy_v0(self):
        """Find an article using the original V0 hash"""

        # Simulate unsuccessful V2 and V1 lookups
        # followed by a successful V0 lookup.
        self.mock_filter.return_value.first.side_effect = [
            None,
            None,
            self.article,
        ]

        self.assertEqual(
            find_existing_article(self.text),
            self.article,
        )

        # Verify that all three hashing versions are checked
        # in order from newest to oldest.
        self.assertEqual(
            self.mock_filter.call_args_list,
            [
                call(hash=self.hash_v2),
                call(hash=self.hash_v1),
                call(hash=self.hash_v0),
            ],
        )

    def test_article_not_found(self):
        """Return None when no matching article exists"""

        # Simulate unsuccessful lookups for all hashing versions.
        self.mock_filter.return_value.first.return_value = None

        self.assertIsNone(
            find_existing_article(self.text)
        )

        # Verify that all hashing versions are checked
        # before determining that an article does not exist.
        self.assertEqual(
            self.mock_filter.call_args_list,
            [
                call(hash=self.hash_v2),
                call(hash=self.hash_v1),
                call(hash=self.hash_v0),
            ],
        )

class ArticleCreationTests(SimpleTestCase):
    """Article Creation and Duplicate Prevention"""

    def setUp(self):
        # Define sample article data.
        self.title = "Council approves proposal"
        self.link = "https://example.com/article"
        self.text = "The council approved the proposal."
        self.publisher = MagicMock()
        self.article = MagicMock()

        # Mock article lookup to avoid querying the database.
        lookup_patch = patch(
            "stories.services.article_manager.find_existing_article"
        )
        self.mock_lookup = lookup_patch.start()
        self.addCleanup(lookup_patch.stop)

        # Mock article creation to avoid inserting database records.
        create_patch = patch(
            "stories.services.article_manager.Article.objects.create"
        )
        self.mock_create = create_patch.start()
        self.addCleanup(create_patch.stop)

    def test_new_article_defaults_to_unknown_paywall_status(self):
        field = Article._meta.get_field("ispaywalled")
        self.assertEqual(field.column, "isPaywalled")
        self.assertTrue(field.blank)
        self.assertTrue(field.null)
        self.mock_lookup.return_value = None
        self.mock_create.side_effect = Article
        article = get_or_create_article(self.title, self.link, self.text, Publisher(pk=1))
        self.assertIsNone(article.ispaywalled)

    def test_automatic_paywall_default_requires_new_article_at_save_time(self):
        self.mock_create.side_effect = Article
        for suggestion in (None, False, True):
            with self.subTest(suggestion=suggestion):
                options = {"ispaywalled": suggestion, "paywall_auto": True}
                self.mock_lookup.return_value = None
                created = get_or_create_article(self.title, self.link, self.text, Publisher(pk=1), **options)
                self.assertIs(created.ispaywalled, False)
                self.mock_lookup.return_value = self.article
                for saved in (True, False, None):
                    self.article.ispaywalled = saved
                    reused = get_or_create_article(self.title, self.link, self.text, self.publisher, **options)
                    self.assertIs(reused.ispaywalled, saved)
                    reused.save.assert_not_called()

    def test_paywall_status_on_creation_and_reuse(self):
        for value in (None, False, True):
            with self.subTest(value=value):
                self.mock_lookup.return_value = None
                self.mock_create.side_effect = Article
                article = get_or_create_article(self.title, self.link, self.text, Publisher(pk=1),
                                                ispaywalled=value)
                self.assertIs(article.ispaywalled, value)
            for saved in (None, False, True):
                with self.subTest(value=value, saved=saved):
                    self.article.reset_mock()
                    self.article.ispaywalled = saved
                    self.mock_lookup.return_value = self.article
                    reused = get_or_create_article(self.title, self.link, self.text, self.publisher,
                                                   ispaywalled=value)
                    self.assertIs(reused.ispaywalled, value)
                    if value is saved:
                        reused.save.assert_not_called()
                    else:
                        reused.save.assert_called_once_with(update_fields=["ispaywalled"])

    def test_return_existing_article(self):
        """Return an existing article without creating a duplicate"""

        # Simulate finding an existing article in the database.
        self.mock_lookup.return_value = self.article

        result = get_or_create_article(
            self.title,
            self.link,
            self.text,
            self.publisher,
        )

        # Verify that the existing article is returned.
        self.assertEqual(result, self.article)

        # Verify that the article text was used for lookup.
        self.mock_lookup.assert_called_once_with(self.text)

        # Verify that a duplicate article was not created.
        self.mock_create.assert_not_called()

    def test_reuse_preserves_original_or_missing_attribution(self):
        self.mock_lookup.return_value = self.article
        for original in (None, MagicMock()):
            with self.subTest(original=original):
                self.article.added_by_user = original
                result = get_or_create_article(
                    self.title, self.link, self.text, self.publisher,
                    added_by_user=MagicMock(is_authenticated=True),
                )
                self.assertIs(result, self.article)
                self.assertIs(result.added_by_user, original)
                result.save.assert_not_called()
        self.mock_create.assert_not_called()

    def test_new_article_without_authenticated_user(self):
        self.mock_lookup.return_value = None
        for kwargs in ({}, {"added_by_user": MagicMock(is_authenticated=False)}):
            with self.subTest(kwargs=kwargs):
                get_or_create_article(self.title, self.link, self.text, self.publisher, **kwargs)
                self.assertIsNone(self.mock_create.call_args.kwargs["added_by_user"])

    def test_create_new_article(self):
        """Create a new article using the current normalized hash"""

        # Simulate an article that does not exist in the database.
        self.mock_lookup.return_value = None
        self.mock_create.return_value = self.article
        user = MagicMock(is_authenticated=True)

        # Mock the timestamp to verify the dateaccessed field.
        with patch(
            "stories.services.article_manager.timezone.now"
        ) as mock_now:

            result = get_or_create_article(
                self.title,
                self.link,
                self.text,
                self.publisher,
                added_by_user=user,
            )

            # Verify that the new article contains the correct
            # metadata, normalized hash, and access timestamp.
            self.mock_create.assert_called_once_with(
                title=self.title,
                link=self.link,
                hash=hash_article_v2(self.text),
                publisherid=self.publisher,
                ispaywalled=None,
                added_by_user=user,
                dateaccessed=mock_now.return_value,
            )

        # Verify that the article was checked before creation.
        self.mock_lookup.assert_called_once_with(self.text)

        # Verify that the newly created article is returned.
        self.assertEqual(result, self.article)
