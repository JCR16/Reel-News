# Source Attribution
# Reel News team: Tests email requirements and duplicate detection during signup.
# Test framework: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from accounts.forms import SignUpForm


class SignUpEmailValidationTests(SimpleTestCase):
    """
    Verify email normalization and uniqueness validation
    during public account registration.
    """

    def setUp(self):
        self.form = SignUpForm()

        # Retrieve the configured Django user model.
        self.User = get_user_model()

        # Mock database queries to avoid accessing PostgreSQL.
        patcher = patch.object(self.User.objects, "filter")
        self.mock_filter = patcher.start()
        self.addCleanup(patcher.stop)

        # By default, the submitted email is not registered.
        self.mock_filter.return_value.exists.return_value = False

    def test_email_required(self):
        """Verify that registration requires an email address."""
        self.assertTrue(self.form.fields["email"].required)

    def test_invalid_email_format(self):
        """Reject incorrectly formatted email addresses."""
        with self.assertRaises(ValidationError):
            self.form.fields["email"].clean("invalid-email")

    def test_unique_email_accepted(self):
        """Accept an email that is not already registered."""
        self.form.cleaned_data = {
            "email": "new@example.com",
        }

        result = self.form.clean_email()

        self.assertEqual(result, "new@example.com")

        self.mock_filter.assert_called_once_with(
            email__iexact="new@example.com"
        )

        self.mock_filter.return_value.exists.assert_called_once_with()

    def test_email_normalization(self):
        """Normalize capitalization and surrounding whitespace."""
        for email in (
            "New@Example.com",
            "NEW@EXAMPLE.COM",
            "  new@example.com  ",
        ):
            with self.subTest(email=email):
                self.mock_filter.reset_mock()

                self.form.cleaned_data = {"email": email}

                result = self.form.clean_email()

                self.assertEqual(result, "new@example.com")

                self.mock_filter.assert_called_once_with(
                    email__iexact="new@example.com"
                )

    def test_duplicate_email_rejected(self):
        """Reject an email that is already registered."""
        self.mock_filter.return_value.exists.return_value = True

        self.form.cleaned_data = {
            "email": "existing@example.com",
        }

        with self.assertRaisesMessage(
            ValidationError,
            "An account with this email address already exists.",
        ):
            self.form.clean_email()

        self.mock_filter.assert_called_once_with(
            email__iexact="existing@example.com"
        )

    def test_duplicate_email_case_insensitive(self):
        """Reject duplicate emails regardless of capitalization."""
        self.mock_filter.return_value.exists.return_value = True

        for email in (
            "Existing@Example.com",
            "EXISTING@EXAMPLE.COM",
            "  existing@example.com  ",
        ):
            with self.subTest(email=email):
                self.mock_filter.reset_mock()

                self.form.cleaned_data = {"email": email}

                with self.assertRaisesMessage(
                    ValidationError,
                    "An account with this email address already exists.",
                ):
                    self.form.clean_email()

                self.mock_filter.assert_called_once_with(
                    email__iexact="existing@example.com"
                )