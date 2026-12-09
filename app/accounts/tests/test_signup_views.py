# Source Attribution
# Reel News team: Tests account creation, invalid submissions, and uniqueness conflicts.
# Test framework: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.test import SimpleTestCase, RequestFactory
from django.urls import reverse

from accounts.views import signup


class SignUpViewTests(SimpleTestCase):
    """
    Verify account registration, form validation,
    and database uniqueness conflict handling.
    """

    def start_patch(self, target):
        """Mock a dependency referenced by the signup view."""
        patcher = patch(f"accounts.views.{target}")
        mock = patcher.start()
        self.addCleanup(patcher.stop)
        return mock

    def setUp(self):
        self.factory = RequestFactory()

        # Create a mock user representing a registered account.
        self.user = MagicMock(spec=get_user_model())

        # Mock the signup form and its validation.
        self.mock_form_class = self.start_patch("SignUpForm")
        self.form = self.mock_form_class.return_value
        self.form.is_valid.return_value = True
        self.form.save.return_value = self.user

        # Mock transaction management to avoid database access.
        self.mock_atomic = self.start_patch("transaction.atomic")

        # Mock authentication and response generation.
        self.mock_login = self.start_patch("login")
        self.mock_redirect = self.start_patch("redirect")
        self.mock_render = self.start_patch("render")

        # Valid registration data used by POST requests.
        self.signup_data = {
            "username": "test_user",
            "email": "test@example.com",
            "password1": "TestPassword123!",
            "password2": "TestPassword123!",
        }

    def create_post_request(self):
        """Construct a registration POST request."""
        return self.factory.post(
            reverse("signup"),
            data=self.signup_data,
        )

    def create_integrity_error(self, constraint_name):
        """
        Simulate a PostgreSQL integrity error containing
        the violated constraint or unique index name.
        """
        cause = Exception("Database integrity violation")
        cause.diag = MagicMock()
        cause.diag.constraint_name = constraint_name

        error = IntegrityError("Account creation failed")
        error.__cause__ = cause

        return error

    def test_signup_get(self):
        """Display an empty registration form for GET requests."""
        request = self.factory.get(reverse("signup"))

        response = signup(request)

        self.mock_form_class.assert_called_once_with()

        self.mock_render.assert_called_once_with(
            request,
            "registration/signup.html",
            {"form": self.form},
        )

        self.form.is_valid.assert_not_called()
        self.form.save.assert_not_called()
        self.mock_atomic.assert_not_called()
        self.mock_login.assert_not_called()
        self.mock_redirect.assert_not_called()

        self.assertIs(response, self.mock_render.return_value)

    def test_signup_success(self):
        """Save a valid account, authenticate, and redirect."""
        request = self.create_post_request()

        response = signup(request)

        self.mock_form_class.assert_called_once_with(request.POST)
        self.form.is_valid.assert_called_once_with()
        self.mock_atomic.assert_called_once_with()
        self.form.save.assert_called_once_with()

        self.mock_login.assert_called_once_with(
            request,
            self.user,
        )

        self.mock_redirect.assert_called_once_with("feed")

        self.form.add_error.assert_not_called()
        self.mock_render.assert_not_called()

        self.assertIs(response, self.mock_redirect.return_value)

    def test_signup_invalid_form(self):
        """Redisplay an invalid form without creating an account."""
        request = self.create_post_request()

        self.form.is_valid.return_value = False

        response = signup(request)

        self.mock_form_class.assert_called_once_with(request.POST)
        self.form.is_valid.assert_called_once_with()

        self.form.save.assert_not_called()
        self.mock_atomic.assert_not_called()
        self.mock_login.assert_not_called()
        self.mock_redirect.assert_not_called()

        self.mock_render.assert_called_once_with(
            request,
            "registration/signup.html",
            {"form": self.form},
        )

        self.assertIs(response, self.mock_render.return_value)

    def test_signup_duplicate_email_conflict(self):
        """
        Display an email validation error when PostgreSQL
        rejects a duplicate email during account creation.
        """
        request = self.create_post_request()

        self.form.save.side_effect = self.create_integrity_error(
            "auth_user_email_unique_ci"
        )

        response = signup(request)

        self.form.is_valid.assert_called_once_with()
        self.mock_atomic.assert_called_once_with()
        self.form.save.assert_called_once_with()

        self.form.add_error.assert_called_once_with(
            "email",
            "An account with this email address already exists.",
        )

        self.mock_login.assert_not_called()
        self.mock_redirect.assert_not_called()

        self.mock_render.assert_called_once_with(
            request,
            "registration/signup.html",
            {"form": self.form},
        )

        self.assertIs(response, self.mock_render.return_value)

    def test_signup_unrelated_integrity_error(self):
        """
        Propagate unrelated integrity errors instead of
        incorrectly reporting them as duplicate emails.
        """
        for constraint_name in (
            "auth_user_username_key",
            "unrelated_constraint",
            None,
        ):
            with self.subTest(constraint_name=constraint_name):
                request = self.create_post_request()

                # Reset mocks between scenarios.
                self.form.reset_mock()
                self.mock_atomic.reset_mock()
                self.mock_login.reset_mock()
                self.mock_redirect.reset_mock()
                self.mock_render.reset_mock()

                error = self.create_integrity_error(
                    constraint_name
                )

                self.form.save.side_effect = error

                with self.assertRaises(IntegrityError) as context:
                    signup(request)

                self.assertIs(context.exception, error)

                self.form.save.assert_called_once_with()
                self.form.add_error.assert_not_called()
                self.mock_login.assert_not_called()
                self.mock_redirect.assert_not_called()
                self.mock_render.assert_not_called()

    def test_signup_integrity_error_without_cause(self):
        """
        Safely propagate integrity errors that do not
        contain PostgreSQL diagnostic information.
        """
        request = self.create_post_request()

        error = IntegrityError("Unknown integrity error")
        self.form.save.side_effect = error

        with self.assertRaises(IntegrityError) as context:
            signup(request)

        self.assertIs(context.exception, error)

        self.form.add_error.assert_not_called()
        self.mock_login.assert_not_called()
        self.mock_redirect.assert_not_called()
        self.mock_render.assert_not_called()