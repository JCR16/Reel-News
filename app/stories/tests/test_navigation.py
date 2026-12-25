"""Rendering checks for the shared public navigation."""
import re

from django.contrib.auth.models import AnonymousUser, User
from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from stories.services.saved_search import STORY_STATUS_OPTIONS


@override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
class NavigationTests(SimpleTestCase):
    def test_pages_and_current_item(self):
        user = User(username="reader")
        pages = [
            ("stories/feed.html", {}, "Feed"),
            ("stories/feed.html", {"saved_only": True}, "Saved"),
            ("stories/detail.html", {"can_bookmark": True}, None),
            ("stories/history.html", {}, None),
            ("registration/account_settings.html", {}, "Profile"),
            ("registration/password_change_form.html", {}, "Profile"),
            ("registration/password_change_done.html", {}, "Profile"),
        ]
        for template, extra, active in pages:
            with self.subTest(template=template, active=active):
                html = render_to_string(template, {
                    "user": user, "story": {"storyid": 42}, "csrf_token": "test",
                    "story_status_options": STORY_STATUS_OPTIONS,
                    "story_status_state": {
                        "value": "all", "label": "All stories", "active": False,
                    },
                    **extra,
                })
                self.assertEqual(html.count('class="navigation-pill"'), 1)
                self.assertEqual(html.count("stories/js/navigation.js"), 1)
                self.assertEqual(html.count("stories/js/feed-session.js"), 1)
                self.assertEqual(html.count("stories/css/navigation.css"), 1)
                nav = html.split('class="navigation-pill"')[1].split("</nav>")[0]
                item_markup = re.findall(
                    r'class="navigation-pill-item"([^>]*)>(.*?)(?:</a>|</button>)',
                    nav,
                    re.S,
                )
                items = [
                    (attrs, re.sub(r"<[^>]*>", "", re.sub(
                        r'<span class="filters-active-count".*?</span>', "", markup, flags=re.S
                    )).strip())
                    for attrs, markup in item_markup
                ]
                self.assertEqual([label for _, label in items], ["Feed", "Saved", "Filters", "Profile"])
                current = [label for attrs, label in items if 'aria-current="page"' in attrs]
                self.assertEqual(current, [active] if active else [])
                self.assertEqual('class="feed-story-actions"' in html, active == "Feed")
                self.assertEqual('id="filters-popup"' in html, active == "Saved")
                filter_button = re.search(r'<button class="navigation-pill-item" id="filters-toggle"([^>]*)>', nav)
                self.assertIsNotNone(filter_button)
                self.assertRegex(nav, r'<button class="navigation-pill-item" id="filters-toggle"[^>]*>\s*<svg')
                self.assertEqual("disabled" in filter_button.group(1), active != "Saved")
                self.assertNotIn('aria-current="page"', filter_button.group(1))
                if active == "Saved":
                    self.assertIn('aria-controls="filters-popup"', nav)
                    self.assertIn('aria-haspopup="dialog"', nav)
                    self.assertIn("stories/js/filters-popup.js", html)
                    self.assertIn("Filtering saved stories", html)
                    self.assertIn('data-filter-search="topics"', html)
                    self.assertIn('data-filter-search="tags"', html)
                    self.assertIn('data-filter-selected-header="topics" hidden', html)
                    self.assertIn('data-filter-selected-header="tags" hidden', html)
                    self.assertIn('id="filter-topics-content" hidden', html)
                    self.assertIn('id="filter-tags-content" hidden', html)
                    self.assertIn('data-filter-summary>All</span>', html)
                    self.assertIn('id="filter-publication-date-content" hidden', html)
                    self.assertIn('id="filter-last-updated-content" hidden', html)
                    self.assertIn('id="filter-date-saved-content" hidden', html)
                    self.assertIn('id="filter-story-status-content" hidden', html)
                    self.assertIn('data-story-status-options', html)
                    self.assertIn('name="story_status" value="all"', html)
                    self.assertIn('name="story_status" value="active"', html)
                    self.assertIn('name="story_status" value="archived"', html)
                    self.assertNotIn("Available in a future update.", html)
                else:
                    self.assertNotIn("stories/js/filters-popup.js", html)
                self.assertIn(f'href="{reverse("feed")}?filter=saved"', nav)
                self.assertIn(f'href="{reverse("account_settings")}"', nav)
                if active != "Feed":
                    self.assertIn(f'data-feed-return href="{reverse("feed")}"', nav)
                if active in ("Profile", "Saved") or template == "stories/detail.html":
                    self.assertEqual(html.count("data-feed-return"), 2)
                if template == "stories/detail.html":
                    self.assertIn('class="story-actions"', html)
                    self.assertIn('class="bookmark-button"', html)
                    self.assertIn('class="share-button"', html)

    def test_guest_popups(self):
        for page in ("feed", "detail", "history"):
            with self.subTest(page=page):
                html = render_to_string(f"stories/{page}.html", {
                    "user": AnonymousUser(), "story": {"storyid": 42}, "stories": [{"id": 42}],
                })
                self.assertEqual(html.count('id="saved-account-prompt"'), 1)
                self.assertIn('popovertarget="saved-account-prompt"', html)
                self.assertEqual('id="bookmark-account-prompt"' in html, page == "feed")
                self.assertIn(f'href="{reverse("login")}"', html)
                self.assertIn(f'href="{reverse("signup")}"', html)

    def test_authentication_and_recovery_exclude_navigation(self):
        for page in ("login", "signup", "password_reset_form", "password_reset_done",
                     "password_reset_confirm", "password_reset_complete"):
            with self.subTest(page=page):
                context = {"validlink": True} if page == "password_reset_confirm" else {}
                html = render_to_string(f"registration/{page}.html", context)
                self.assertNotIn("navigation-pill", html)
                self.assertNotIn("stories/js/navigation.js", html)
                self.assertEqual(html.count("stories/js/feed-session.js"), 1)
                self.assertIn(f'data-feed-return href="{reverse("feed")}"', html)
