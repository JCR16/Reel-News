from django import template
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

register = template.Library()
validate_web_url = URLValidator(schemes=["http", "https"])


@register.filter(name="publisher_logo")
def web_url(value):
    if not value:
        return ""
    url = value.strip()
    try:
        validate_web_url(url)
    except ValidationError:
        return ""
    return url


def attribution_text(value):
    text = (value or "").strip()
    if "://" in text or text.lower().startswith(("//", "www.")):
        return ""
    return text


@register.simple_tag
def image_attribution(creator, provider, original_page, license_name):
    creator = attribution_text(creator)
    provider = attribution_text(provider)
    page = web_url(original_page)
    if creator:
        prefix = f"Photo by {creator}"
        if provider:
            prefix += " on"
    elif provider:
        prefix = "Image:"
    elif page:
        prefix = "View original image"
    else:
        prefix = ""
    return {
        "credit": f"{prefix} {provider}" if provider else prefix,
        "prefix": prefix,
        "provider": provider,
        "page": page,
        "license": attribution_text(license_name),
    }
