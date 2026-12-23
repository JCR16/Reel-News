from django import template
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

register = template.Library()
validate_logo = URLValidator(schemes=["http", "https"])


@register.filter
def publisher_logo(value):
    if not value:
        return ""
    url = value.strip()
    try:
        validate_logo(url)
    except ValidationError:
        return ""
    return url
