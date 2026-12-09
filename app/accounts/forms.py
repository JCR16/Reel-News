# Source Attribution
# Reel News team: Implements signup and profile validation and routes reset email through the project's mail service.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import logging

from django.conf import settings
from django.contrib.auth.forms import PasswordResetForm
from django.urls import reverse

from accounts.services.noreply import forgot_password_html, send_email
            
from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

class SignUpForm(UserCreationForm):
    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "email")

    def clean_email(self):
        """
        Prevent registration using an existing email address,
        regardless of capitalization.
        """

        # Normalize the submitted email address.
        email = self.cleaned_data["email"].strip().lower()

        # Retrieve the configured Django user model.
        User = get_user_model()

        # Check whether the email is already registered.
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )

        return email
logger = logging.getLogger(__name__)


class ResendPasswordResetForm(PasswordResetForm):
    """Password reset form that sends its email through Resend."""

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        # Build the full reset link from the pieces Django prepared.
        path = reverse(
            "password_reset_confirm",
            kwargs={"uidb64": context["uid"], "token": context["token"]},
        )
        reset_url = f"{context['protocol']}://{context['domain']}{path}"

        # In development, show the link in the terminal so you can test.
        if settings.DEBUG:
            logger.warning("Password reset link: %s", reset_url)

        try:
            send_email(
                to=to_email,
                subject="Reset your Reel News password",
                html=str(forgot_password_html(reset_url)),
            )
        except Exception:
            # Don't reveal failures to the visitor.
            logger.exception("Could not send the password reset email.")

class ProfileForm(forms.ModelForm):
    """Lets a logged-in user change their username and email."""

    current_password = forms.CharField(
        label="Current password",
        widget=forms.PasswordInput,
        required=False,
        help_text="Required only when changing your email.",
    )

    class Meta:
        model = get_user_model()
        fields = ("username", "email")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = True

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        User = get_user_model()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )
        return email

    def clean(self):
        cleaned = super().clean()
        new_email = cleaned.get("email")
        old_email = (self.initial.get("email") or "").lower()

        # Changing the email changes where password resets go,
        # so ask for the current password.
        if new_email and new_email != old_email:
            if not self.instance.check_password(cleaned.get("current_password") or ""):
                self.add_error(
                    "current_password",
                    "Enter your current password to change your email.",
                )
        return cleaned
 
class UsernameForm(forms.ModelForm):
    """Change only the username."""

    class Meta:
        model = get_user_model()
        fields = ("username",)

class EmailChangeForm(forms.ModelForm):
    """Change the email after confirming the current password."""

    email = forms.EmailField(label="New email", required=True)
    current_password = forms.CharField(
        label="Current password",
        strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    class Meta:
        model = get_user_model()
        fields = ("email",)

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        User = get_user_model()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(
                "An account with this email address already exists."
            )
        return email

    def clean_current_password(self):
        password = self.cleaned_data["current_password"]
        if not self.instance.check_password(password):
            raise forms.ValidationError("Your current password is incorrect.")
        return password