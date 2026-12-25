"""Keyword matching within a user's accessible bookmark queryset."""

from django.db.models import Exists, OuterRef, Q

from stories.models import RevisionArticle, StoryRevision, StoryTag, Tag

SCOPES = {
    "all": ("All fields", "Search across all searchable attributes", "Search saved stories…"),
    "headline": ("Headline", "Search story headlines", "Search headlines…"),
    "summary": ("Summary", "Search story summaries", "Search summaries…"),
    "publisher": ("Publisher", "Search associated publisher names", "Search publishers…"),
    "topic": ("Topic", "Search assigned story topics", "Search topics…"),
    "tag": ("Tag", "Search assigned story tags", "Search tags…"),
}


def saved_scope(params):
    # Accept repeated parameters and older single values. Use a stable order for history.
    requested = {key for value in params.getlist("scope") for key in value.split(",")}
    keys = [key for key in SCOPES if key in requested and key != "all"]
    if "all" in requested or not keys or len(keys) == len(SCOPES) - 1:
        return ["all"]
    return keys


def published_bookmark_revisions():
    return StoryRevision.objects.filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum=OuterRef("storyid__publishedrevisionnum"),
        status="Published",
    )


def search_saved_stories(bookmarks, query, scopes=("all",)):
    tags = StoryTag.objects.filter(storyid_id=OuterRef("storyid_id"), tagid__name__icontains=query)
    sources = RevisionArticle.objects.filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum=OuterRef("revisionnum"),
        articleid__publisherid__name__icontains=query,
    )
    conditions = {
        "headline": Q(headline__icontains=query),
        "summary": Q(summary__icontains=query),
        "publisher": Q(Exists(sources)),
        "topic": Q(Exists(tags.filter(tagid__type=Tag.Type.TOPIC))),
        "tag": Q(Exists(tags.filter(tagid__type=Tag.Type.TAG))),
    }
    match = Q()
    for key, condition in conditions.items():
        if "all" in scopes or key in scopes:
            match |= condition
    matching_revision = published_bookmark_revisions().filter(match)
    return bookmarks.filter(Exists(matching_revision))


def filter_stories_by_tags(stories, *, topic_ids=(), tag_ids=(), story_id_field="storyid_id"):
    """Apply OR-within-category and AND-between-category tag filters without duplicate rows."""
    for tag_type, tag_ids_for_type in (
        (Tag.Type.TOPIC, topic_ids),
        (Tag.Type.TAG, tag_ids),
    ):
        if tag_ids_for_type:
            matching_tags = StoryTag.objects.filter(
                storyid_id=OuterRef(story_id_field),
                tagid_id__in=tag_ids_for_type,
                tagid__type=tag_type,
            )
            stories = stories.filter(Exists(matching_tags))
    return stories
