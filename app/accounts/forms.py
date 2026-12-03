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