from ipaddress import ip_address
from urllib.parse import urlsplit

from django import template
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.templatetags.static import static
from django.utils.text import Truncator


register = template.Library()
validate_image_url = URLValidator(schemes=["https", "http"])


def _public_image(url, secure):
    """Check URL syntax and literal hosts without DNS or network requests."""
    if not url:
        return False
    try:
        validate_image_url(url)
        parts = urlsplit(url)
        if parts.username is not None or parts.port == 0 or (secure and parts.scheme != "https"):
            return False
    except (ValidationError, ValueError):
        return False

    host = parts.hostname.rstrip(".")
    try:
        address = ip_address(host)
    except ValueError:
        return "." in host and not host.endswith((".localhost", ".local", ".internal"))
    return address.is_global and not address.is_multicast


@register.inclusion_tag("stories/_share_preview.html")
def share_preview(request, path, revision=None, image=None):
    # The detail view has already selected the public revision for this URL.
    title = "Reel News"
    description = "Explore the latest stories, their sources, and published updates on Reel News."
    if revision is not None:
        title = " ".join((revision.headline or "").split()) or title
        summary = " ".join((revision.summary or "").split())
        description = Truncator(summary).chars(200) or title

    if not _public_image(image, request.is_secure()):
        image = static("stories/images/reel-news-preview.png")
    return {
        "title": title,
        "description": description,
        "image": request.build_absolute_uri(image),
        "url": request.build_absolute_uri(path),
        "type": "article" if revision is not None else "website",
    }
