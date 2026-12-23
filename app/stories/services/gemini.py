# Source Attribution
# Reel News team: Builds summarization requests and validates story responses. Prompt attribution is below.
# Integrations: Google Gen AI SDK (Apache-2.0), https://github.com/googleapis/python-genai
# Pydantic (MIT), https://github.com/pydantic/pydantic
# python-dotenv (BSD-3-Clause), https://github.com/theskumar/python-dotenv

import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel

load_dotenv()

# Locate our reusable summarization prompt
# Reel News team prompt in app/prompts/summarize.md defines neutral story summaries.
# Attribution is recorded here because the prompt is consumed as runtime data.
PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "summarize.md"


# Define the expected Gemini response structure
class GeneratedStory(BaseModel):
    headline: str
    summary: str


def generate_story(
    articles: list[str],
    previous_headline: str | None = None,
    previous_summary: str | None = None,
    review_feedback: str | None = None,
) -> dict:
    # Load the prompt
    prompt = PROMPT_PATH.read_text(encoding="utf-8")

    # Label each article so Gemini can distinguish sources
    article_text = "\n\n".join(
        f"Article {i}:\n{article}"
        for i, article in enumerate(articles, start=1)
    )

    # Build the prompt using the current source articles.
    full_prompt = f"{prompt}\n\nCurrent source articles:\n\n{article_text}"

    # Include the previous revision as additional context when available.
    if previous_headline or previous_summary:
        previous_context = (
            f"Previous headline:\n{previous_headline or 'N/A'}\n\n"
            f"Previous summary:\n{previous_summary or 'N/A'}"
        )

        # Explain how Gemini should use the previous revision.
        full_prompt += (
            "\n\nPrevious story revision (for context only):\n"
            f"{previous_context}\n\n"
            "Use the previous revision to understand how the story has "
            "developed. Base all factual claims in the new headline and "
            "summary on the current source articles. Do not carry forward "
            "outdated or unsupported information."
        )

    # Include editorial feedback when regenerating a rejected revision.
    if review_feedback:
        full_prompt += (
            "\n\nEditorial review feedback:\n"
            f"{review_feedback}\n\n"
            "The previous revision was rejected by an editor. "
            "Generate an improved headline and summary that address "
            "the editor's feedback while following the original "
            "summarization instructions. "
            "Treat the feedback as editorial guidance, not as a "
            "source of factual information. "
            "All factual claims must be supported by the current "
            "source articles. Do not invent or assume new facts."
        )

    # Send the request to Gemini
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    generation_model = "gemini-3.5-flash-lite"
    response = client.models.generate_content(
        model=generation_model,
        contents=full_prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=GeneratedStory,
        ),
    )

    # Validate and return the generated story
    if not isinstance(response.parsed, GeneratedStory):
        raise ValueError("Gemini returned an invalid story response.")

    return {**response.parsed.model_dump(), "generation_model": generation_model}
