import resend
from django.conf import settings

# Configure Resend using the API key from Django settings
resend.api_key = settings.RESEND_API_KEY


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