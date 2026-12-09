# Source Attribution
# Reel News team: Extracts and normalizes article text, title, and metadata from fetched pages.
# Integration: Scrapling StealthyFetcher (BSD-3-Clause), https://github.com/D4Vinci/Scrapling

"""
Reel News - Article Scraper

Fetches a news article with Scrapling and returns its title, text,
publisher, authors, and publication date.
"""

import json
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

from scrapling import StealthyFetcher

# Optional: not needed for one-off scraping, but harmless
StealthyFetcher.configure(adaptive=True)


#settings

# Domain -> the exact name used in the Publisher table.
# Match these to your own database spellings.

#Add more post winter break
PUBLISHER_BY_DOMAIN = {
    "foxnews.com": "Fox News",
    "motherjones.com": "Mother Jones",
    "bbc.com": "BBC",
}

# Paragraphs starting with these are not article text.
JUNK_STARTS = (
    "Get the latest updates",
    "By entering your email",
    "Subscribed",
    "You've successfully subscribed",
    "This material may not be published",
    "Follow the twists and turns",       # BBC newsletter promo
)

# A photo credit at the end of a caption, such as "(Reuters)"
CAPTION_END = re.compile(
    r"\([^()]*(Reuters|AP|Getty|Sipa|Fox News|Photo)[^()]*\)\s*$"
)

MIN_BODY_CHARS = 300     # shorter than this usually means a paywall or bot block


class ScrapeError(Exception):
    """Raised when an article could not be scraped usefully."""


#helpers

def get_publisher_name(url: str) -> str | None:
    """Match the URL's domain to a known publisher name."""
    host = urlparse(url).netloc.lower().removeprefix("www.")
    for domain, name in PUBLISHER_BY_DOMAIN.items():
        if host == domain or host.endswith("." + domain):
            return name
    return None


def _json_ld_items(page):
    """Yield every dictionary found in the page's JSON-LD scripts."""
    for script in page.css('script[type="application/ld+json"]'):
        try:
            data = json.loads(script.get_all_text(strip=True))
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data])
        for item in items:
            if isinstance(item, dict):
                yield item


def get_authors(page) -> list[str]:
    """Return author names from JSON-LD or meta tags (may be empty)."""
    names = []

    for item in _json_ld_items(page):
        author = item.get("author")
        if not author:
            continue
        for a in (author if isinstance(author, list) else [author]):
            name = a.get("name") if isinstance(a, dict) else a
            if isinstance(name, str) and name.strip():
                names.append(name.strip())

    if not names:
        for selector in ('meta[name="author"]', 'meta[property="article:author"]'):
            for tag in page.css(selector):
                value = tag.attrib.get("content", "").strip()
                if value and not value.startswith("http"):
                    names.append(value)

    return list(dict.fromkeys(names))          # remove duplicates, keep order


def get_date_published(page) -> datetime | None:
    """Return the publication time as a UTC-aware datetime, or None."""
    candidates = []

    for item in _json_ld_items(page):
        if item.get("datePublished"):
            candidates.append(item["datePublished"])

    for selector in (
        'meta[property="article:published_time"]',
        'meta[name="article:published_time"]',
        'meta[name="date"]',
    ):
        for tag in page.css(selector):
            value = tag.attrib.get("content", "").strip()
            if value:
                candidates.append(value)

    for tag in page.css("time"):
        value = tag.attrib.get("datetime", "").strip()
        if value:
            candidates.append(value)

    for value in candidates:
        try:
            parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            continue
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed

    return None


def _is_caption_wrapper(p) -> bool:
    """True if the paragraph sits inside a photo caption or similar wrapper."""
    parent = getattr(p, "parent", None)
    if parent is None:
        return False
    tag = (getattr(parent, "tag", "") or "").lower()
    css_class = (parent.attrib.get("class", "") or "").lower()
    return tag in ("figure", "figcaption") or any(
        word in css_class for word in ("caption", "pullquote", "pull-quote")
    )


def get_body_text(page) -> str:
    """Return the article's paragraphs, cleaned and de-duplicated."""
    paragraphs = page.css("article p")
    
    if not paragraphs:
        paragraphs = page.css(".post__content .article-content p")

    seen, chunks = set(), []
    for p in paragraphs:
        text = p.get_all_text(separator=" ", strip=True)
        text = re.sub(r"\s+([,.;:!?)])", r"\1", text)   # no space before punctuation
        text = re.sub(r"\(\s+", "(", text)              # no space after "("

        if not text or text in seen or text.startswith(JUNK_STARTS):
            continue
        if text.isupper():                  # ALL-CAPS promo headlines
            continue
        if CAPTION_END.search(text):        # captions with photo credits
            continue
        if _is_caption_wrapper(p):          # captions and pull quotes by structure
            continue

        seen.add(text)
        chunks.append(text)

    return "\n\n".join(chunks)


#main entry

def scrape_article(url: str) -> dict:
    """Scrape one article. Raises ScrapeError if the result is unusable."""
    page = StealthyFetcher.fetch(url)

    headline_elements = page.css("h1")
    title = (
        headline_elements[0].get_all_text(strip=True)
        if headline_elements else None
    )
    if not title:
        raise ScrapeError("No headline found.")

    body_text = get_body_text(page)
    if len(body_text) < MIN_BODY_CHARS:
        raise ScrapeError(
            f"Article text too short ({len(body_text)} characters). "
            "The page may be paywalled or blocking scrapers."
        )

    return {
        "title": title,
        "link": url,
        "text": body_text,
        "publisher": get_publisher_name(url),     # a name, or None if unknown
        "authors": get_authors(page),             # list of names, may be empty
        "date_published": get_date_published(page),   # datetime or None
    }


#quick test

if __name__ == "__main__":
    test_url = "placeholder"
    result = scrape_article(test_url)

    print(f"Headline:  {result['title']}")
    print(f"Publisher: {result['publisher']}")
    print(f"Authors:   {result['authors']}")
    print(f"Published: {result['date_published']}")
    print("=" * 50)
    print(result["text"])