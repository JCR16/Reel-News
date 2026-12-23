from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import OperationalError
from django.test import SimpleTestCase, override_settings
from django.urls import include, path, reverse


def unavailable(request):
    raise OperationalError("private database details")


def restricted(request):
    raise PermissionDenied("private permission details")


urlpatterns = [
    path("restricted/", restricted),
    path("unavailable/", unavailable),
    path("", include("config.urls")),
]


@override_settings(
    DEBUG=False, ROOT_URLCONF=__name__,
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class PermissionDeniedTests(SimpleTestCase):
    def restricted_panel(self):
        with self.assertLogs("django.request", level="WARNING"):
            response = self.client.get("/restricted/")
        self.assertEqual(response.status_code, 403)
        self.assertTemplateUsed(response, "403.html")
        self.assertTemplateUsed(response, "stories/error_base.html")
        self.assertTemplateUsed(response, "stories/_navigation.html")
        self.assertTemplateUsed(response, "stories/_navigation_assets.html")
        html = response.content.decode()
        self.assertNotIn("private permission details", html)
        self.assertNotIn("PermissionDenied", html)
        panel = html.split("</main>")[0]
        self.assertIn("Access restricted", panel)
        self.assertIn("You don't have permission to access this page.", panel)
        self.assertIn(f'data-feed-return href="{reverse("feed")}">Back to Feed</a>', panel)
        return panel

    def test_guest_can_log_in(self):
        self.assertIn(f'href="{reverse("login")}">Log In</a>', self.restricted_panel())

    def test_signed_in_reader_has_no_login_action(self):
        with patch("django.contrib.auth.get_user", return_value=get_user_model()(username="reader")):
            panel = self.restricted_panel()
        self.assertNotIn(reverse("login"), panel)
        self.assertNotIn("Log In", panel)


@override_settings(DEBUG=False, ROOT_URLCONF=__name__)
class ErrorPageTests(SimpleTestCase):
    @override_settings(STORAGES={
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    })
    def test_missing_page_has_feed_action_and_navigation(self):
        with self.assertLogs("django.request", level="WARNING"):
            response = self.client.get("/missing-page/")
        self.assertEqual(response.status_code, 404)
        self.assertTemplateUsed(response, "404.html")
        self.assertTemplateUsed(response, "stories/error_base.html")
        html = response.content.decode()
        self.assertRegex(html, r">\s*404\s*</div>")
        self.assertIn("Page not found", html)
        self.assertIn("The page you're looking for may have been moved or no longer exists.", html)
        self.assertIn("Back to Feed", html)
        self.assertEqual(html.count(f'data-feed-return href="{reverse("feed")}"'), 2)
        self.assertIn('class="navigation-pill"', html)
        self.assertIn('popovertarget="saved-account-prompt"', html)
        self.assertIn('id="feed-profile-toggle"', html)
        for asset in ("navigation.css", "feed-session.js", "navigation.js"):
            self.assertIn(asset, html)

    def test_database_failure_after_post_offers_get_retry_without_request_context(self):
        self.client.raise_request_exception = False
        with self.assertLogs("django.request", level="ERROR"):
            response = self.client.post("/unavailable/?private=query")
        self.assertEqual(response.status_code, 500)
        self.assertTemplateUsed(response, "500.html")
        self.assertTemplateUsed(response, "stories/error_base.html")
        html = response.content.decode()
        self.assertRegex(html, r">\s*500\s*</div>")
        self.assertIn("Something went wrong", html)
        self.assertIn("We encountered an unexpected error. Please try again in a moment.", html)
        self.assertRegex(html, r'(?s)<a class="primary" href="">.*?Try Again\s*</a>')
        self.assertIn(f'<a href="{reverse("feed")}">Back to Feed</a>', html)
        for excluded in ("private database details", "OperationalError", "private=query",
                         "<form", "<script", "<link", "navigation-pill", "feed-profile", "accounts/"):
            self.assertNotIn(excluded, html)

    @override_settings(DEBUG=True)
    def test_debug_uses_django_diagnostics(self):
        self.client.raise_request_exception = False
        for url, status in (("/missing-page/", 404), ("/unavailable/", 500)):
            with self.subTest(status=status), self.assertLogs("django.request", level="WARNING"):
                response = self.client.get(url)
                self.assertEqual(response.status_code, status)
                self.assertTemplateNotUsed(response, "stories/error_base.html")
