"""Validate public story images without fetching them."""
from ipaddress import ip_address
from urllib.parse import parse_qsl, urlencode, urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator


validate_image_url = URLValidator(schemes=["https", "http"])


def public_image(url, secure):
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


def collection_thumbnail(url):
    """Use stable provider widths. Leave other providers and signed URLs alone."""
    parts = urlsplit(url)
    if parts.hostname not in {"images.unsplash.com", "images.pexels.com"}:
        return url
    params = parse_qsl(parts.query, keep_blank_values=True)
    if any(key.lower() in {"s", "sig", "signature", "token"} for key, _ in params):
        return url
    width = next((value for key, value in params if key == "w"), "")
    if width.isdecimal() and 0 < int(width) <= 480:
        return url
    params = [(key, value) for key, value in params if key not in {"w", "h"}]
    params.append(("w", "480"))
    return parts._replace(query=urlencode(params)).geturl()
