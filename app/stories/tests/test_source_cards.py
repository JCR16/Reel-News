from datetime import datetime, timezone

from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings

from stories.models import Article, Publisher


@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class SourceCardTests(SimpleTestCase):
    def render_card(self, published=None, logo=None, country=None, name="Daily News", paywalled=None):
        publisher = Publisher(name=name, logourl=logo, country=country)
        article = Article(
            publisherid=publisher, title="Local news", link="https://example.com/news",
            ispaywalled=paywalled,
            datepublished=published, dateaccessed=datetime(2026, 12, 9, 12, tzinfo=timezone.utc),
        )
        html = render_to_string("stories/detail.html", {
            "story": {"storyid": 10},
            "revision": {"datecreated": datetime(2026, 12, 10, 12, tzinfo=timezone.utc)},
            "sources": [{"articleid": article, "framing_group": "center"}],
        })
        start = html.index('<a class="source-card"')
        return html[start:html.index("</li>", start)]

    def test_copy_action_is_outside_link_with_or_without_publication_date(self):
        for published in (None, datetime(2026, 12, 7, tzinfo=timezone.utc)):
            with self.subTest(published=published):
                card = self.render_card(published=published)
                link, controls = card.split("</a>")
                self.assertIn('href="https://example.com/news"', link)
                self.assertIn('class="source-footer"', link)
                self.assertNotIn("<button", link)
                self.assertIn('<button type="button" class="source-copy"', controls)
                self.assertIn('aria-label="Copy source link"', controls)
                self.assertIn('title="Copy source link"', controls)
                self.assertIn('class="source-copy-status" role="status"', controls)

    def test_paywall_badge_only_for_explicit_true(self):
        for value in (True, False, None):
            with self.subTest(value=value):
                card = self.render_card(paywalled=value)
                if value is True:
                    self.assertLess(card.index("source-title"), card.index("source-badges"))
                    self.assertLess(card.index("source-badges"), card.index("source-footer"))
                    self.assertIn('title="This article may require a subscription."', card)
                    self.assertIn('aria-describedby="paywall-1-1"', card)
                    self.assertInHTML(
                        '<span id="paywall-1-1" hidden>This article may require a subscription.</span>', card,
                    )
                else:
                    self.assertNotIn("source-badges", card)
                    self.assertNotIn("may require a subscription", card)

    def test_publication_date_and_decorative_logo(self):
        card = self.render_card(
            datetime(2026, 12, 7, 12, tzinfo=timezone.utc),
            "https://example.com/news.svg", "US",
        )
        self.assertInHTML('<time datetime="2026-12-07">Dec 7, 2026</time>', card)
        self.assertLess(card.index("source-location"), card.index("source-title"))
        self.assertLess(card.index("source-title"), card.index("source-date"))
        footer = card.split('class="source-date"', 1)[1]
        self.assertIn("<svg", footer)
        self.assertIn("<time", footer)
        self.assertIn('class="source-logo" src="https://example.com/news.svg" alt=""', card)
        self.assertInHTML('<span class="source-initial">D</span>', card)
        self.assertIn("Daily News", card)
        self.assertIn("USA", card)
        self.assertIn('target="_blank" rel="noopener noreferrer"', card)

    def test_no_date_fallback_or_invalid_logos(self):
        for logo in (None, "", "   ", "bad url", "javascript:alert(1)", "ftp://example.com/logo"):
            with self.subTest(logo=logo):
                card = self.render_card(logo=logo)
                self.assertNotIn("<img", card)
                self.assertInHTML('<span class="source-initial">D</span>', card)
                self.assertNotIn("<time", card)
                self.assertNotIn("source-date", card)
                self.assertIn("Daily News", card)

    def test_initial_is_decorative_and_handles_missing_names(self):
        for name, expected in [("local news", "L"), ("", "?"), (None, "?")]:
            with self.subTest(name=name):
                card = self.render_card(name=name)
                self.assertInHTML(
                    '<span class="source-logo-tile" aria-hidden="true">'
                    f'<span class="source-initial">{expected}</span></span>', card,
                )

    def test_date_and_location_can_appear_independently(self):
        dated = self.render_card(published=datetime(2026, 12, 7, 12, tzinfo=timezone.utc))
        self.assertIn("<time", dated)
        self.assertNotIn("source-location", dated)
        located = self.render_card(country="US")
        self.assertIn("source-location", located)
        self.assertNotIn("source-date", located)
        self.assertNotIn("<time", located)
