"""Keyword matching within a user's accessible bookmark queryset."""

from django.db.models import Exists, OuterRef, Q

from stories.models import RevisionArticle, StoryRevision, StoryTag

SCOPES = {
    "all": ("All fields", "Search across all searchable attributes", "Search saved stories…"),
    "headline": ("Headline", "Search story headlines", "Search headlines…"),
    "summary": ("Summary", "Search story summaries", "Search summaries…"),
    "publisher": ("Publisher", "Search associated publisher names", "Search publishers…"),
    "topic": ("Topic", "Search assigned story tags", "Search topics…"),
}


def saved_scope(params):
    scope = params.get("scope")
    return scope if scope in SCOPES else "all"


def published_bookmark_revisions():
    return StoryRevision.objects.filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum=OuterRef("storyid__publishedrevisionnum"),
        status="Published",
    )


def search_saved_stories(bookmarks, query, scope="all"):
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
        "topic": Q(Exists(tags)),
    }
    match = Q()
    for key, condition in conditions.items():
        if scope in ("all", key):
            match |= condition
    matching_revision = published_bookmark_revisions().filter(match)
    return bookmarks.filter(Exists(matching_revision))
