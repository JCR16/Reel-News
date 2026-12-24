"""Rendering checks for the shared public navigation."""
import re

from django.contrib.auth.models import AnonymousUser, User
from django.template.loader import render_to_string
from django.test import SimpleTestCase, override_settings
from django.urls import reverse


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
                    "user": user, "story": {"storyid": 42}, "csrf_token": "test", **extra,
                })
                self.assertEqual(html.count('class="navigation-pill"'), 1)
                self.assertEqual(html.count("stories/js/navigation.js"), 1)
                self.assertEqual(html.count("stories/js/feed-session.js"), 1)
                self.assertEqual(html.count("stories/css/navigation.css"), 1)
                nav = html.split('class="navigation-pill"')[1].split("</nav>")[0]
                items = re.findall(r'class="navigation-pill-item"([^>]*)>.*?</svg>\s*(\w+)', nav, re.S)
                self.assertEqual([label for _, label in items], ["Feed", "Topics", "Saved", "Profile"])
                current = [label for attrs, label in items if 'aria-current="page"' in attrs]
                self.assertEqual(current, [active] if active else [])
                self.assertEqual('class="feed-story-actions"' in html, active == "Feed")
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
