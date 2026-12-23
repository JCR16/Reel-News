# Source Attribution
# Reel News team: Tests framing classification and response validation with mocked SDK calls.
# Test framework: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from django.test import SimpleTestCase
from pydantic import ValidationError
from unittest.mock import MagicMock, patch, call

from stories.services.bias_classifier import (
    ArticleBias,
    classify_article,
)


class ArticleBiasValidationTests(SimpleTestCase):
    """Article Bias Response Validation"""

    def test_valid_political_labels(self):
        """Accept all supported political framing labels"""

        # Define the supported political classification labels.
        labels = [
            "Left",
            "Lean left",
            "Center",
            "Lean right",
            "Right",
        ]

        # Verify that each political label is accepted
        # and its associated classification data is preserved.
        for label in labels:
            with self.subTest(label=label):
                result = ArticleBias(
                    label=label,
                    confidence=0.85,
                    is_political=True,
                )

                self.assertEqual(result.label, label)
                self.assertEqual(result.confidence, 0.85)
                self.assertTrue(result.is_political)

    def test_valid_nonpolitical_labels(self):
        """Accept all supported nonpolitical framing labels"""

        # Define the supported nonpolitical classification labels.
        labels = [
            "Positive bias",
            "Negative bias",
            "Neutral",
        ]

        # Verify that each nonpolitical label is accepted
        # and its associated classification data is preserved.
        for label in labels:
            with self.subTest(label=label):
                result = ArticleBias(
                    label=label,
                    confidence=0.85,
                    is_political=False,
                )

                self.assertEqual(result.label, label)
                self.assertEqual(result.confidence, 0.85)
                self.assertFalse(result.is_political)

    def test_unclear_label(self):
        """Accept Unclear for political and nonpolitical articles"""

        # Verify that Unclear is supported regardless
        # of the article's political context.
        for is_political in [True, False]:
            with self.subTest(is_political=is_political):
                result = ArticleBias(
                    label="Unclear",
                    confidence=0.40,
                    is_political=is_political,
                )

                self.assertEqual(result.label, "Unclear")
                self.assertEqual(result.confidence, 0.40)
                self.assertEqual(result.is_political, is_political)

    def test_invalid_label(self):
        """Reject unsupported classification labels"""

        # Simulate an unsupported classification label
        # being returned by Gemini.
        with self.assertRaises(ValidationError):
            ArticleBias(
                label="Unknown",
                confidence=0.85,
                is_political=True,
            )

    def test_valid_confidence_scores(self):
        """Accept confidence scores between zero and one"""

        # Test both boundary values and an intermediate value.
        for confidence in [0.0, 0.5, 1.0]:
            with self.subTest(confidence=confidence):
                result = ArticleBias(
                    label="Center",
                    confidence=confidence,
                    is_political=True,
                )

                self.assertEqual(result.confidence, confidence)

    def test_invalid_confidence_scores(self):
        """Reject confidence scores outside the supported range"""

        # Verify that confidence scores below zero
        # or above one raise a validation error.
        for confidence in [-0.01, 1.01]:
            with self.subTest(confidence=confidence):
                with self.assertRaises(ValidationError):
                    ArticleBias(
                        label="Center",
                        confidence=confidence,
                        is_political=True,
                    )

    def test_missing_required_fields(self):
        """Reject incomplete article classification data"""

        # Define a complete and valid classification result.
        data = {
            "label": "Center",
            "confidence": 0.85,
            "is_political": True,
        }

        # Remove each required field individually to verify
        # that incomplete classification results are rejected.
        for field in data:
            with self.subTest(field=field):
                incomplete_data = data.copy()
                del incomplete_data[field]

                with self.assertRaises(ValidationError):
                    ArticleBias(**incomplete_data)

class ArticleClassificationTests(SimpleTestCase):
    """Article Classification Using Gemini"""

    def setUp(self):
        # Define sample article content.
        self.title = "Council approves proposal"
        self.text = "The council approved the proposal."

        # Mock the API key to avoid requiring actual credentials.
        env_patch = patch.dict(
            "os.environ",
            {"GEMINI_API_KEY": "test-api-key"},
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

        # Mock the Gemini client to prevent external API calls.
        client_patch = patch(
            "stories.services.bias_classifier.genai.Client"
        )
        self.mock_client = client_patch.start()
        self.addCleanup(client_patch.stop)

        # Create a simulated Gemini classification response.
        self.response = MagicMock()

        self.response.answers = {
            "is_political": MagicMock(
                choice="Political"
            ),
            "political_framing": MagicMock(
                choice="Center",
                confidence=0.85,
            ),
            "nonpolitical_framing": MagicMock(
                choice="Neutral",
                confidence=0.90,
            ),
        }

        # Configure the mocked client to return the simulated response.
        self.mock_create = (
            self.mock_client.return_value.decisions.create
        )
        self.mock_create.return_value = self.response

    def test_classify_political_article(self):
        """Select the political framing classification"""

        # Simulate Gemini identifying the article as political.
        self.response.answers["is_political"].choice = "Political"

        result = classify_article(self.title, self.text)

        # Verify that the political framing result is selected
        # rather than the nonpolitical framing result.
        self.assertIsInstance(result, ArticleBias)
        self.assertEqual(result.label, "Center")
        self.assertEqual(result.confidence, 0.85)
        self.assertTrue(result.is_political)

        # Verify that classification requires only one API request.
        self.mock_create.assert_called_once()

    def test_classify_nonpolitical_article(self):
        """Select the nonpolitical framing classification"""

        # Simulate Gemini identifying the article as nonpolitical.
        self.response.answers["is_political"].choice = "Nonpolitical"

        result = classify_article(self.title, self.text)

        # Verify that the nonpolitical framing result is selected
        # rather than the political framing result.
        self.assertIsInstance(result, ArticleBias)
        self.assertEqual(result.label, "Neutral")
        self.assertEqual(result.confidence, 0.90)
        self.assertFalse(result.is_political)

        self.mock_create.assert_called_once()

    def test_empty_article_text(self):
        """Reject empty article text before classification"""

        # Test empty and whitespace-only article bodies.
        for text in ["", "   ", "\n\t"]:
            with self.subTest(text=text):

                # Verify that invalid article text raises an error.
                with self.assertRaisesMessage(
                    ValueError,
                    "Article text is required.",
                ):
                    classify_article(self.title, text)

        # Verify that Gemini is never initialized or called
        # when the article body is invalid.
        self.mock_client.assert_not_called()
        self.mock_create.assert_not_called()

    def test_classify_with_feedback(self):
        """Include administrator feedback during reclassification"""

        feedback = "Distinguish quoted opinions from article framing."

        result = classify_article(
            self.title,
            self.text,
            feedback=feedback,
        )

        # Retrieve the article input sent to the mocked Gemini API.
        request = self.mock_create.call_args.kwargs
        self.assertEqual(result.classification_model, request["model"])
        article_input = request["input"][0]["text"]

        # Verify that the original article content is preserved.
        self.assertIn(self.title, article_input)
        self.assertIn(self.text, article_input)

        # Verify that administrator feedback is included.
        self.assertIn("Administrator feedback:", article_input)
        self.assertIn(feedback, article_input)

        # Verify that Gemini is instructed to prioritize
        # the article itself when determining classification.
        self.assertIn(
            "base the final classification on the article itself",
            article_input,
        )

    def test_classify_without_feedback(self):
        """Classify an article without administrator feedback"""

        classify_article(self.title, self.text)

        # Retrieve the article input sent to Gemini.
        request = self.mock_create.call_args.kwargs
        article_input = request["input"][0]["text"]

        # Verify that the headline and article body are included
        # without introducing administrator feedback.
        self.assertEqual(
            article_input,
            f"Article headline:\n{self.title}\n\n"
            f"Article body:\n{self.text}",
        )

    def test_classify_with_empty_feedback(self):
        """Ignore empty or whitespace-only administrator feedback"""

        # Test different representations of absent feedback.
        for feedback in [None, "", "   ", "\n\t"]:
            with self.subTest(feedback=feedback):

                classify_article(
                    self.title,
                    self.text,
                    feedback=feedback,
                )

                # Retrieve the most recent classification request.
                request = self.mock_create.call_args.kwargs
                article_input = request["input"][0]["text"]

                # Verify that empty feedback does not introduce
                # an unnecessary feedback section.
                self.assertNotIn(
                    "Administrator feedback:",
                    article_input,
                )

    def test_incomplete_classification_response(self):
        """Reject incomplete Gemini classification responses"""

        # Store the complete response for comparison.
        complete_answers = self.response.answers.copy()

        # Remove each required answer individually to simulate
        # an incomplete classification response from Gemini.
        for answer in complete_answers:
            with self.subTest(answer=answer):
                self.response.answers = complete_answers.copy()
                del self.response.answers[answer]

                # Verify that incomplete responses are rejected.
                with self.assertRaisesMessage(
                    ValueError,
                    "Incomplete article classification response.",
                ):
                    classify_article(self.title, self.text)

    def test_empty_classification_response(self):
        """Reject responses containing no classification answers"""

        # Simulate missing or empty answers returned by Gemini.
        for answers in [None, {}]:
            with self.subTest(answers=answers):
                self.response.answers = answers

                with self.assertRaisesMessage(
                    ValueError,
                    "Incomplete article classification response.",
                ):
                    classify_article(self.title, self.text)

    def test_invalid_article_context(self):
        """Reject unsupported article contexts"""

        # Simulate Gemini returning an unsupported context
        # instead of Political or Nonpolitical.
        self.response.answers["is_political"].choice = "Unknown"

        with self.assertRaisesMessage(
            ValueError,
            "Invalid article context.",
        ):
            classify_article(self.title, self.text)

    def test_invalid_classification_label(self):
        """Reject unsupported framing labels returned by Gemini"""

        # Simulate an invalid political framing classification.
        self.response.answers["political_framing"].choice = "Unknown"

        # Verify that Pydantic rejects the unsupported label.
        with self.assertRaises(ValidationError):
            classify_article(self.title, self.text)

    def test_invalid_classification_confidence(self):
        """Reject invalid confidence scores returned by Gemini"""

        # Simulate a confidence score outside the valid range.
        self.response.answers["political_framing"].confidence = 1.5

        # Verify that Pydantic rejects the invalid confidence score.
        with self.assertRaises(ValidationError):
            classify_article(self.title, self.text)

    def test_api_failure(self):
        """Propagate Gemini API errors to the calling service"""

        # Simulate an unsuccessful Gemini API request.
        self.mock_create.side_effect = RuntimeError("API unavailable")

        # Verify that the error is propagated so the story manager
        # can handle the unsuccessful classification.
        with self.assertRaisesMessage(
            RuntimeError,
            "API unavailable",
        ):
            classify_article(self.title, self.text)

    def test_classification_request(self):
        """Submit the correct classification request to Gemini"""

        result = classify_article(self.title, self.text)

        # Verify that the Gemini client uses the expected
        # API credentials and API version.
        self.mock_client.assert_called_once_with(
            api_key="test-api-key",
            http_options={"api_version": "v1beta"},
        )

        # Verify that only one classification request is made.
        self.mock_create.assert_called_once()

        # Retrieve the arguments submitted to Gemini.
        request = self.mock_create.call_args.kwargs

        # Verify the expected classification model and input type.
        self.assertEqual(request["model"], "gemini-decision-1")
        self.assertEqual(result.classification_model, request["model"])
        self.assertEqual(len(request["input"]), 1)
        self.assertEqual(request["input"][0]["type"], "text")

        # Verify that classification questions were loaded
        # from the JSON prompt file.
        self.assertTrue(request["questions"])
