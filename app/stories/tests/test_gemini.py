from unittest.mock import patch

from django.test import SimpleTestCase

from stories.services.gemini import GeneratedStory, generate_story


class GeminiGenerationTests(SimpleTestCase):
    @patch.dict("os.environ", GEMINI_API_KEY="test-key")
    @patch("stories.services.gemini.genai.Client")
    def test_returns_model_used_for_request(self, client):
        generate = client.return_value.models.generate_content
        generate.return_value.parsed = GeneratedStory(
            headline="Headline", summary="Summary"
        )

        result = generate_story(["Article text"])

        generate.assert_called_once()
        self.assertEqual(result, {
            "headline": "Headline",
            "summary": "Summary",
            "generation_model": generate.call_args.kwargs["model"],
        })
