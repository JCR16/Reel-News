# Source Attribution
# Reel News team: Formats password reset messages and sends them through Resend.
# Integrations: Resend Python SDK (MIT), https://github.com/resend/resend-python
# Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

import resend
from django.conf import settings
from django.utils.html import format_html

# Configure Resend using the API key from Django settings
resend.api_key = settings.RESEND_API_KEY


def forgot_password_html(reset_url):
    """Render a password reset email using an application-generated URL."""
    return format_html(
        """
<div lang="en" style="background:#f4f5f7; padding:24px 12px;">
  <div style="max-width:520px; margin:0 auto; padding:24px;
              background:#ffffff; color:#1f2937; font-family:Arial,sans-serif;
              font-size:16px; line-height:1.5;">
    <p style="margin:0 0 12px; font-weight:bold;">Reel News</p>
    <h1 style="margin:0 0 16px; font-size:24px;">Reset your password</h1>
    <p>Use the link below to choose a new password for your Reel News account.</p>
    <p style="margin:24px 0;">
      <a href="{reset_url}" style="display:inline-block; padding:12px 20px;
         background:#1f2937; color:#ffffff; border-radius:6px;
         font-weight:bold; text-decoration:none;">Reset password</a>
    </p>
    <p>If the button doesn’t work, copy and paste this link into your browser.</p>
    <p style="overflow-wrap:anywhere; word-break:break-all;">
      <a href="{reset_url}" style="color:#1d4ed8;">{reset_url}</a>
    </p>
    <p>If you didn’t request a password reset, you can ignore this email.</p>
  </div>
</div>
""",
        reset_url=reset_url,
    )


def send_email(to, subject, html):
    """
    Send an email using the Resend API.

    Args:
        to (str): Recipient's email address.
        subject (str): Subject of the email.
        html (str): HTML content of the email.

    Returns:
        dict: Response from the Resend API.
    """
    return resend.Emails.send({
        "from": "Reel News <noreply@reelnews.org>",
        "to": to,
        "subject": subject,
        "html": html
    })
