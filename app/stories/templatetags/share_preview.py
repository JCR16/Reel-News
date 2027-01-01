from django import template
from django.templatetags.static import static
from django.utils.text import Truncator

from stories.services.story_images import public_image


register = template.Library()


@register.inclusion_tag("stories/_share_preview.html")
def share_preview(request, path, revision=None, image=None):
    # The detail view has already selected the public revision for this URL.
    title = "Reel News"
    description = "Explore the latest stories, their sources, and published updates on Reel News."
    if revision is not None:
        title = " ".join((revision.headline or "").split()) or title
        summary = " ".join((revision.summary or "").split())
        description = Truncator(summary).chars(200) or title

    if not public_image(image, request.is_secure()):
        image = static("stories/images/reel-news-preview.png")
    return {
        "title": title,
        "description": description,
        "image": request.build_absolute_uri(image),
        "url": request.build_absolute_uri(path),
        "type": "article" if revision is not None else "website",
    }
