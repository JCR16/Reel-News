from unittest.mock import Mock, patch

from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied
from django.http import Http404
from django.middleware.csrf import get_token
from django.test import RequestFactory, SimpleTestCase
from django.urls import resolve, reverse

from stories.forms import PublisherAdminForm
from stories.models import Publisher
from stories.services.publisher_logo import LogoIssue, LogoResult


class PublisherLogoLookupTests(SimpleTestCase):
    def setUp(self):
        self.admin = admin.site._registry[Publisher]
        self.publisher = Publisher(pk=7, name="Saved name", landingpage="https://saved.example/",
                                   logourl="https://saved.example/manual.png")
        self.user = Mock(is_active=True, is_authenticated=True, is_staff=True)
        self.user.has_perm.return_value = True
        self.add_url = reverse("admin:stories_publisher_find_logo")
        self.edit_url = reverse("admin:stories_publisher_find_logo", args=[7])
        self.lookup = self.enterContext(patch("stories.admin.discover_publisher_logo_result"))
        self.lookup.return_value = LogoResult(url="https://cdn.example/new.png")
        self.get_object = self.enterContext(patch.object(self.admin, "get_object", return_value=self.publisher))

    def request(self, url, page="https://edited.example/", csrf=True, method="post"):
        request = getattr(RequestFactory(), method)(url, {"landingpage": page})
        request.user = self.user
        if csrf:
            request.META["HTTP_X_CSRFTOKEN"] = get_token(request)
            request.COOKIES["csrftoken"] = request.META["CSRF_COOKIE"]
        match = resolve(url)
        return match.func(request, **match.kwargs)

    def test_form_uses_add_and_object_specific_urls_without_discovery(self):
        for obj, url in ((None, self.add_url), (self.publisher, self.edit_url)):
            form = PublisherAdminForm(instance=obj)
            self.assertIn(f'data-logo-lookup="{url}"', str(form["logourl"]))
            self.assertIn("stories/js/publisher-logo.js", form.Media.js)
        self.lookup.assert_not_called()

    def test_publisher_urls_use_single_line_admin_widgets(self):
        form = PublisherAdminForm(instance=self.publisher)
        for name in ("logourl", "landingpage"):
            html = str(form[name])
            self.assertIn('type="url"', html)
            self.assertIn('class="vURLField"', html)
            self.assertIn(f'href="{getattr(self.publisher, name)}"', html)
            self.assertNotIn("<textarea", html)

    def test_get_and_missing_csrf_are_rejected(self):
        self.assertEqual(self.request(self.add_url, method="get").status_code, 405)
        for url in (self.add_url, self.edit_url):
            self.assertEqual(self.request(url, csrf=False).status_code, 403)
        self.lookup.assert_not_called()

    def test_staff_and_model_permissions(self):
        self.user.has_perm.return_value = False
        for url, perm in ((self.add_url, "add"), (self.edit_url, "change")):
            with self.assertRaises(PermissionDenied):
                self.request(url)
            self.user.has_perm.assert_called_with(f"stories.{perm}_publisher")
        self.user.is_staff = False
        self.assertEqual(self.request(self.add_url).status_code, 302)
        self.user = AnonymousUser()
        self.assertEqual(self.request(self.edit_url).status_code, 302)
        self.lookup.assert_not_called()

    def test_change_requires_matching_object_and_object_permission(self):
        with patch.object(self.admin, "has_change_permission", return_value=False) as permission:
            with self.assertRaises(PermissionDenied):
                self.request(self.edit_url)
            self.assertIs(permission.call_args.args[1], self.publisher)
        self.get_object.return_value = None
        with self.assertRaises(Http404):
            self.request(self.edit_url)
        self.lookup.assert_not_called()

    def test_lookup_uses_unsaved_landing_page_without_persisting_changes(self):
        with patch.object(Publisher, "save") as save:
            for url in (self.add_url, self.edit_url):
                response = self.request(url)
                self.assertEqual(response.status_code, 200)
                self.assertJSONEqual(response.content, {"url": "https://cdn.example/new.png"})
                self.lookup.assert_called_once_with("https://edited.example/")
                self.lookup.reset_mock()
            save.assert_not_called()
        self.assertEqual(self.publisher.landingpage, "https://saved.example/")
        self.assertEqual(self.publisher.logourl, "https://saved.example/manual.png")
        self.get_object.assert_called_once()

    def test_invalid_landing_page_never_reaches_service(self):
        for page in ("  ", "invalid", "file:///tmp/icon"):
            self.assertEqual(self.request(self.add_url, page).status_code, 400)
        self.lookup.assert_not_called()

    def test_only_safe_failure_reasons_are_returned(self):
        self.lookup.return_value = LogoResult(issue=LogoIssue.UNSAFE)
        response = self.request(self.edit_url)
        self.assertEqual(response.status_code, 422)
        self.assertJSONEqual(response.content, {"error": "Unsafe destination"})
        self.lookup.side_effect = RuntimeError("sensitive details")
        response = self.request(self.add_url)
        self.assertEqual(response.status_code, 502)
        self.assertJSONEqual(response.content, {"error": "Discovery failed"})
