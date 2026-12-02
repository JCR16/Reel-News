import os
from typing import Literal

from dotenv import load_dotenv
from google import genai
from google.genai import types
from pydantic import BaseModel
from pathlib import Path

# Load local settings so the Gemini key is available to the Python process
load_dotenv()

# Find the prompt relative to this file so it works from any directory.
PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "classify_bias.md"

class ArticleBias(BaseModel):
    """Define the response field and allowed labels for Gemini."""

    # Center means the political coverage was assessable with no clear leaning
    # Unclear means the article did not support a political rating
    label: Literal["Left", "Lean left", "Center", "Lean right", "Right", "Unclear"]


def classify_article(title: str, text: str) -> str:
    """Return a political framing label for one source article.

    Return "Unclear" when the article does not support a political rating.
    """

    # Require article body text before making an API call
    if not text.strip():
        raise ValueError("Article text is required.")

    # Read the team's classification instructions from the shared prompt file.
    prompt = PROMPT_PATH.read_text(encoding="utf-8")

    # Use the same API key as story generation
    client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

    # Identify the original headline and body so Gemini can weigh them separately
    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=f"Article headline:\n{title}\n\nArticle body:\n{text}",
        config=types.GenerateContentConfig(
            system_instruction=prompt,
            response_mime_type="application/json",
            response_schema=ArticleBias,
        ),
    )

    # A parsing failure is an error. Unclear is a valid classification
    if not isinstance(response.parsed, ArticleBias):
        raise ValueError("Gemini returned an invalid article bias response.")

    return response.parsed.label