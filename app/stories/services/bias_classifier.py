# Source Attribution
# Reel News team: Builds article framing requests and validates labels and confidence. Prompt attribution is below.
# Integrations: Google Gen AI SDK (Apache-2.0), https://github.com/googleapis/python-genai
# Pydantic (MIT), https://github.com/pydantic/pydantic
# python-dotenv (BSD-3-Clause), https://github.com/theskumar/python-dotenv

import os
import json
from typing import Literal

from dotenv import load_dotenv
from google import genai
from pydantic import BaseModel, Field
from pathlib import Path

# Load local settings so the Gemini key is available to the Python process
load_dotenv()

# Find the prompt relative to this file so it works from any directory.
# Reel News team prompt in app/prompts/classify_bias.json defines article framing labels and confidence.
# Attribution is recorded here because the prompt is consumed as runtime data.
PROMPT_PATH = Path(__file__).resolve().parents[2] / "prompts" / "classify_bias.json"

# Classification labels based on article type
PoliticalLabel = Literal[
    "Left", "Lean left", "Center", "Lean right", "Right"
]

NonPoliticalLabel = Literal[
    "Positive bias", "Negative bias", "Neutral"
]

class ArticleBias(BaseModel):
    """Define the response field and allowed labels for Gemini."""

    # Unclear label can apply to any type of article
    label: PoliticalLabel | NonPoliticalLabel | Literal["Unclear"]
    confidence: float = Field(ge=0.0, le=1.0)
    is_political: bool


class ClassifiedArticleBias(ArticleBias):
    """Validated classification with the model selected locally for the request."""

    classification_model: str


def classify_article(title: str,
                     text: str,
                     feedback: str | None = None
) -> ClassifiedArticleBias:
    """Determine article context, framing label, and confidence score."""

    # Require article body text before making an API call
    if not text.strip():
        raise ValueError("Article text is required.")

    # Load classification questions and criteria
    questions = json.loads(PROMPT_PATH.read_text(encoding="utf-8"))

    # Initialize Gemini client
    client = genai.Client(
        api_key=os.environ["GEMINI_API_KEY"],
        http_options={"api_version": "v1beta"}
    )

    # Prepare article content for classification
    article_input = f"Article headline:\n{title}\n\nArticle body:\n{text}"

    # Include optional administrator feedback for reclassification
    if feedback and feedback.strip():
        article_input += (
            f"\n\nAdministrator feedback:\n{feedback.strip()}"
            "\nConsider this feedback when reevaluating the article, "
            "but base the final classification on the article itself."
        )

    # Evaluate all classification questions in a single API request
    classification_model = "gemini-decision-1"
    response = client.decisions.create(
        model=classification_model,
        input=[
            {
                "type": "text",
                "text": article_input # Allows feedback to be incorporated
            }
        ],
        questions=questions
    )

    # Verify that Gemini returned all required classification results
    required_answers = {
        "is_political",
        "political_framing",
        "nonpolitical_framing"
    }

    if not response.answers or not required_answers.issubset(response.answers):
        raise ValueError("Incomplete article classification response.")

    # Determine whether the article is political
    context = response.answers["is_political"].choice

    if context not in ("Political", "Nonpolitical"):
        raise ValueError("Invalid article context.")

    is_political = context == "Political"

    # Select the appropriate classification system
    if is_political:
        result = response.answers["political_framing"]
    else:
        result = response.answers["nonpolitical_framing"]

    # Validate and return classification results
    return ClassifiedArticleBias(
        label=result.choice,
        confidence=result.confidence,
        is_political=is_political,
        classification_model=classification_model,
    )
