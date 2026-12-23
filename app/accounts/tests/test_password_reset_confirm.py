from datetime import datetime, timedelta
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.test import SimpleTestCase, override_settings
from django.urls import reverse
from django.utils.http import urlsafe_base64_encode


@override_settings(
    DEBUG=False,
    SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
    STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}},
)
class PasswordResetConfirmTests(SimpleTestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model(pk=12, username="reader", email="reader@example.com")
        self.enterContext(patch.object(user_model._default_manager, "get", return_value=self.user))

    def reset_url(self, token):
        uid = urlsafe_base64_encode(str(self.user.pk).encode())
        return reverse("password_reset_confirm", args=[uid, token])

    def assert_recovery_page(self, token):
        response = self.client.get(self.reset_url(token))
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["validlink"])
        self.assertTemplateUsed(response, "stories/error_base.html")
        html = response.content.decode()
        self.assertIn("Reset link invalid or expired", html)
        self.assertIn("This password reset link is no longer valid. Request a new link to continue.", html)
        self.assertIn(f'class="primary" href="{reverse("password_reset")}">Request New Link</a>', html)
        self.assertIn(f'href="{reverse("login")}">Back to Login</a>', html)
        for excluded in ("<form", "new_password", "navigation-pill", token, self.user.email):
            self.assertNotIn(excluded, html)

    def test_invalid_token(self):
        self.assert_recovery_page("invalid-token")

    def test_expired_token(self):
        past = datetime.now() - timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 60)
        with patch.object(default_token_generator, "_now", return_value=past):
            token = default_token_generator.make_token(self.user)
        self.assert_recovery_page(token)

    def test_valid_token_redirects_to_password_form(self):
        token = default_token_generator.make_token(self.user)
        response = self.client.get(self.reset_url(token), follow=True)
        self.assertEqual(response.redirect_chain, [(self.reset_url("set-password"), 302)])
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["validlink"])
        self.assertTemplateUsed(response, "registration/auth_base.html")
        html = response.content.decode()
        for expected in ("Choose a new password", '<form method="post">', "csrfmiddlewaretoken",
                         'name="new_password1"', 'name="new_password2"', "Change password"):
            self.assertIn(expected, html)
        self.assertNotIn("Request New Link", html)
