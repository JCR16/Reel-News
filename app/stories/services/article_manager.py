# Source Attribution
# Reel News team: Normalizes article text and handles article hashing, lookup, and creation.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import hashlib
import unicodedata
import html
from stories.models import Article
from django.utils import timezone

# Maintains compataibility with existing database hashes (no normalization) ~ 12.05.2026 12am
def hash_article_legacy_v0(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()

# Maintains compatibility with existing database hashes ~ 12.06.2026 9:40am
def hash_article_legacy_v1(text: str) -> str:
    # Normalize newline characters to maintain consistent article hashes
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\n", "\r\n")

    return hashlib.sha256(text.encode("utf-8")).hexdigest()

# Strong normalization to assist with scraping
# Accounts for trailing whitespaces, inconsistent paragraph spaicing, invisible chars, etc.
def normalize_article(text: str) -> str:
    # Decode HTML character entities
    text = html.unescape(text)

    # Normalize Unicode character representations
    text = unicodedata.normalize("NFC", text)

    # Normalize quotation marks and apostrophes
    text = text.replace("‘", "'").replace("’", "'")
    text = text.replace("“", '"').replace("”", '"')

    # Remove invisible formatting characters
    text = text.replace("\u200b", "")
    text = text.replace("\ufeff", "")

    # Normalize whitespace, tabs, and line breaks
    text = " ".join(text.split())

    return text

# Current implementation of hashing an entry ~ 12.06.2026 9:54am
def hash_article_v2(text: str) -> str:
    normalized_text = normalize_article(text)

    return hashlib.sha256(
        normalized_text.encode("utf-8")
    ).hexdigest()

def find_existing_article(text: str):
    # Check current normalized hash (V2)
    article_hash = hash_article_v2(text)
    existing_article = Article.objects.filter(hash=article_hash).first()

    if existing_article:
        return existing_article

    # Check legacy newline-normalized hash (V1)
    legacy_hash = hash_article_legacy_v1(text)
    existing_article = Article.objects.filter(hash=legacy_hash).first()

    if existing_article:
        return existing_article

    # Check original unnormalized hash (V0)
    legacy_hash = hash_article_legacy_v0(text)
    return Article.objects.filter(hash=legacy_hash).first()


# Callers that omit the field must not clear a reused article's status.
PAYWALL_UNSET = object()


def get_or_create_article(title: str, link: str, text: str, publisher, added_by_user=None,
                          *, ispaywalled=PAYWALL_UNSET, paywall_auto: bool = False):
    # Check whether the article already exists
    existing_article = find_existing_article(text)

    if existing_article:
        if not paywall_auto and ispaywalled is not PAYWALL_UNSET and existing_article.ispaywalled != ispaywalled:
            existing_article.ispaywalled = ispaywalled
            existing_article.save(update_fields=["ispaywalled"])
        return existing_article

    if ispaywalled is PAYWALL_UNSET:
        ispaywalled = None

    # Create a new Article record
    return Article.objects.create(
        title=title,
        link=link,
        hash=hash_article_v2(text),
        publisherid=publisher,
        ispaywalled=False if paywall_auto else ispaywalled,
        added_by_user=(
            added_by_user if getattr(added_by_user, "is_authenticated", False) else None
        ),
        dateaccessed=timezone.now(),
    )
