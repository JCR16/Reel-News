# Source Attribution
# Reel News team: Builds the public feed, saved feed, story detail, and published revision history.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE


from django.contrib.auth.views import redirect_to_login
from django.conf import settings
from django.db import InterfaceError, OperationalError
from django.db.models import Case, Count, Exists, F, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce, Lower, Trim
from django.http import Http404
from django.views.defaults import page_not_found
from django.shortcuts import render, get_object_or_404
from .models import Story, StoryRevision, RevisionArticle, Tag
from .services.saved_grouping import COLLECTION_GROUP_OPTIONS, GROUP_OPTIONS, group_saved_stories
from .services.saved_search import (
    COLLECTION_DATE_FILTERS,
    DATE_FILTERS,
    DATE_FILTER_OPTIONS,
    STORY_STATUS_OPTIONS,
    SCOPES,
    filter_stories_by_dates,
    filter_stories_by_status,
    filter_stories_by_tags,
    published_bookmark_revisions,
    saved_date_filter_state,
    saved_story_status_state,
    saved_scope,
    search_saved_stories,
)
from accounts.services import collection_manager
from accounts.services.bookmark_manager import get_bookmarks, is_bookmarked


SAVED_SORTS = {
    "saved": ("Date saved", "saved_date", "Newest", "Oldest"),
    "updated": ("Last updated", "revision_date", "Newest", "Oldest"),
    "headline": ("Headline", "headline", "Z–A", "A–Z"),
    "sources": ("Source count", "source_count", "Most", "Fewest"),
}


COLLECTION_SORTS = {"added": ("Date added", "added_date", "Newest", "Oldest"), **SAVED_SORTS}


def _sort_saved(stories, query, *, in_collection=False):
    options = COLLECTION_SORTS if in_collection else SAVED_SORTS
    default = "added" if in_collection else "saved"
    sort = query.get("sort", default)
    direction = query.get("direction", "asc" if sort == "headline" else "desc")
    if sort not in options or direction not in ("asc", "desc"):
        sort, direction = default, "desc"
    label, field, descending, ascending = options[sort]

    reverse = direction == "desc"

    def sort_key(story):
        item = story[field]
        if field == "headline":
            item = (item or "").strip().casefold() or None
        missing = item is None
        return (not missing if reverse else missing, item)

    # Stable passes keep ties in ID order and missing values last in either direction.
    stories.sort(key=lambda story: story["id"])
    stories.sort(key=sort_key, reverse=reverse)
    return {
        "options": options, "key": sort, "direction": direction,
        "label": label, "order": descending if reverse else ascending,
    }


def _saved_filter_choices():
    choices = {Tag.Type.TOPIC: [], Tag.Type.TAG: []}
    tags = Tag.objects.filter(
        type__in=(Tag.Type.TOPIC, Tag.Type.TAG),
    ).values_list("tagid", "name", "type")
    for tag_id, name, tag_type in tags:
        name = (name or "").strip()
        if name:
            choices[tag_type].append({"id": tag_id, "name": name})
    for entries in choices.values():
        entries.sort(key=lambda entry: (entry["name"].casefold(), entry["name"]))
    return choices


def _saved_filter_ids(params, choices):
    selected = {}
    for parameter, category in (("topic", Tag.Type.TOPIC), ("tag", Tag.Type.TAG)):
        available = {choice["id"] for choice in choices[category]}
        ids = []
        for value in params.getlist(parameter):
            try:
                tag_id = int(value)
            except (TypeError, ValueError):
                continue
            if tag_id > 0 and tag_id in available and tag_id not in ids:
                ids.append(tag_id)
        selected[category] = ids
    return selected


def _saved_members(user, collection):
    bookmarks = get_bookmarks(user)
    if collection is not None:
        # The composite bookmark join includes both the story and its owner.
        bookmarks = bookmarks.filter(collection_memberships__collectionid=collection.pk).annotate(
            addedat=F("collection_memberships__addedat"),
        )
    return bookmarks


def feed(request, *, collection=None):
    in_collection = collection is not None
    saved_only = in_collection or request.GET.get("filter") == "saved"
    categories = COLLECTION_DATE_FILTERS if in_collection else DATE_FILTERS
    group_options = COLLECTION_GROUP_OPTIONS if in_collection else GROUP_OPTIONS
    try:
        if saved_only and not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        filter_choices = _saved_filter_choices() if saved_only else None
        selected_filter_ids = _saved_filter_ids(request.GET, filter_choices) if saved_only else None
        date_filter_states, date_ranges = (
            saved_date_filter_state(request.GET, categories=categories) if saved_only else (None, None)
        )
        story_status_state = saved_story_status_state(request.GET) if saved_only else None
        stories = _load_feed_stories(
            request,
            saved_only=saved_only,
            collection=collection,
            selected_filter_ids=selected_filter_ids,
            date_ranges=date_ranges,
            story_status=story_status_state["value"] if saved_only else "all",
        )
        query = request.GET.get("q", "").strip() if saved_only else ""
        filters_active = bool(
            (selected_filter_ids and any(selected_filter_ids.values()))
            or date_ranges
            or (story_status_state and story_status_state["active"])
        )
        if saved_only:
            sorting = _sort_saved(stories, request.GET, in_collection=in_collection)
            group = request.GET.get("group", "")
            if group not in group_options:
                group = ""
            groups = group_saved_stories(stories, group, filter_choices)
        total = (
            _saved_members(request.user, collection).filter(Exists(published_bookmark_revisions())).count()
            if query or filters_active else len(stories)
        )
    except (OperationalError, InterfaceError):
        return render(request, "stories/feed.html", {"feed_unavailable": True}, status=503)

    context = {"stories": stories}
    if in_collection:
        context["collection"] = collection
    if saved_only:
        context["saved_only"] = True
        context["search_query"] = query
        scopes = saved_scope(request.GET)
        context["search_scope"] = {
            "keys": scopes, "options": SCOPES,
            "selected": SCOPES[scopes[0]] if len(scopes) == 1 else SCOPES["all"],
        }
        context["saved_total"] = total
        context["sorting"] = sorting
        context["grouping"] = {
            "key": group, "label": group_options[group], "options": group_options, "groups": groups,
        }
        context["filter_choices"] = filter_choices
        context["selected_filter_ids"] = selected_filter_ids
        context["date_filter_options"] = DATE_FILTER_OPTIONS
        context["date_filter_state"] = date_filter_states
        context["story_status_options"] = STORY_STATUS_OPTIONS
        context["story_status_state"] = story_status_state
        context["selected_date_filters"] = {
            key: state for key, state in date_filter_states.items() if state["active"]
        }
        context["selected_filter_choices"] = {
            category: [
                choice for choice in filter_choices[category]
                if choice["id"] in selected_filter_ids[category]
            ]
            for category in (Tag.Type.TOPIC, Tag.Type.TAG)
        }
        context["filters_active"] = filters_active
        requested_filter_set_id = request.GET.get("filter_set", "")
        context["saved_filter_set_id"] = (
            requested_filter_set_id
            if requested_filter_set_id.isascii()
            and requested_filter_set_id.isdecimal()
            and 0 < int(requested_filter_set_id) <= 2_147_483_647
            else ""
        )
        context.update(_collection_settings())
        context["saved_filter_set_limit"] = getattr(
            settings, "SAVED_FILTER_SET_LIMIT", 25,
        )
    return render(request, "stories/feed.html", context)


def _revision_source_count():
    source_counts = RevisionArticle.objects.filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum=OuterRef("revisionnum"),
    ).order_by().values("storyid_id").annotate(total=Count("*")).values("total")
    return Coalesce(Subquery(source_counts), 0)


def _load_feed_stories(
    request, *, saved_only=False, selected_filter_ids=None, date_ranges=None,
    story_status="all", collection=None,
):
    bookmarked_ids = set()
    if saved_only:
        # The bookmark service includes publicly accessible archived stories
        # and orders bookmarks from newest to oldest.
        bookmarks = _saved_members(request.user, collection)
        query = request.GET.get("q", "").strip()
        if query:
            bookmarks = search_saved_stories(bookmarks, query, saved_scope(request.GET))
        bookmarks = filter_stories_by_status(bookmarks, story_status)
        if selected_filter_ids:
            bookmarks = filter_stories_by_tags(
                bookmarks,
                topic_ids=selected_filter_ids[Tag.Type.TOPIC],
                tag_ids=selected_filter_ids[Tag.Type.TAG],
            )
        if date_ranges:
            bookmarks = filter_stories_by_dates(
                bookmarks,
                date_ranges=date_ranges,
            )
        if collection is not None:
            return _collection_cards(bookmarks, request.user)
        story_entries = (
            (bookmark.storyid, bookmark.datecreated)
            for bookmark in bookmarks
        )
    else:
        stories = Story.objects.filter(
            status="Published",
            publishedrevisionnum__isnull=False,
        ).order_by("storyid")
        if request.user.is_authenticated:
            bookmarked_ids = set(
                get_bookmarks(request.user).values_list("storyid_id", flat=True)
            )
        story_entries = ((story, None) for story in stories)

    results = []
    annotations = _card_annotations()
    for story, saved_date in story_entries:
        revision = StoryRevision.objects.filter(
            storyid_id=story.storyid, revisionnum=story.publishedrevisionnum, status="Published",
        ).annotate(**annotations).first()
        if revision is None:
            continue
        entry = _story_card(story, revision, saved_only or story.storyid in bookmarked_ids,
                            request.user.is_authenticated)
        if saved_only:
            entry["saved_date"] = saved_date
            entry["status"] = story.status
        results.append(entry)

    if not saved_only:
        results.sort(
            key=lambda entry: (entry["revision_date"] is not None, entry["revision_date"]),
            reverse=True,
        )

    return results


def _collection_settings():
    return {
        "collection_limit": settings.COLLECTION_LIMIT,
        "collection_story_limit": settings.COLLECTION_STORY_LIMIT,
        "collection_field_limits": collection_manager.COLLECTION_FIELD_LIMITS,
    }


def _card_annotations():
    earlier_publications = StoryRevision.objects.all().filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum__lt=OuterRef("revisionnum"),
        status="Published",
    )

    return {"source_count": _revision_source_count(), "is_updated": Exists(earlier_publications)}


def _story_card(story, revision, bookmarked, can_bookmark):
    return {
        "id": story.storyid,
        "headline": revision.headline,
        "summary": revision.summary,
        "image": story.imageurl,
        "source_count": revision.source_count,
        "revision_date": revision.datecreated,
        "is_updated": revision.is_updated,
        "bookmarked": bookmarked,
        "can_bookmark": can_bookmark,
    }


def saved_collection(request, collection_id):
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    try:
        collection = collection_manager.get_collection(request.user, collection_id)
    except collection_manager.CollectionNotFound:
        raise Http404("Collection not found.") from None
    return feed(request, collection=collection)


def _collection_cards(bookmarks, user):
    members = list(bookmarks)
    # Fetch only current public revisions, retaining membership order below.
    revisions = {
        revision.storyid_id: revision for revision in StoryRevision.objects.filter(
            storyid_id__in=[member.storyid_id for member in members],
            revisionnum=F("storyid__publishedrevisionnum"),
            status="Published",
        ).annotate(**_card_annotations())
    }
    return [
        {
            **_story_card(member.storyid, revisions[member.storyid_id], True, user.is_authenticated),
            "added_date": member.addedat,
            "saved_date": member.datecreated,
            "status": member.storyid.status,
        }
        for member in members if member.storyid_id in revisions
    ]


class StoryUnavailable(Http404):
    pass


class VersionUnavailable(Http404):
    def __init__(self, story_id):
        super().__init__("Version unavailable")
        self.story_id = story_id


def public_page_not_found(request, exception):
    if isinstance(exception, VersionUnavailable):
        return render(request, "stories/version_unavailable.html",
                      {"story_id": exception.story_id}, status=404)
    if isinstance(exception, StoryUnavailable):
        return render(request, "stories/story_unavailable.html", status=404)
    return page_not_found(request, exception)


def _public_story(story_id):
    # Only offer version recovery once both public lookups succeed.
    try:
        story = get_object_or_404(
            Story,
            storyid=story_id,
            status__in=("Published", "Archived"),
            publishedrevisionnum__isnull=False,
        )
        published_revision = get_object_or_404(
            StoryRevision,
            storyid_id=story.storyid,
            revisionnum=story.publishedrevisionnum,
            status="Published",
        )
    except Http404:
        raise StoryUnavailable("Story unavailable") from None
    return story, published_revision


def story_detail(request, story_id, revision_num=None):
    story, published_revision = _public_story(story_id)

    # If no specific revision was requested, display the
    # currently published revision.
    if revision_num is None or revision_num == story.publishedrevisionnum:
        revision = published_revision

    else:
        # Retrieve the requested historical revision.
        # Only published revisions are publicly accessible.
        try:
            revision = get_object_or_404(
                StoryRevision,
                storyid_id=story.storyid,
                revisionnum=revision_num,
                status="Published",
            )
        except Http404:
            raise VersionUnavailable(story.storyid) from None

    # Determine whether the user is viewing an older revision.
    is_historical = (
        revision.revisionnum != story.publishedrevisionnum
    )

    # Calculate the public-facing version number.
    # Only published revisions contribute to the version count.
    version_num = StoryRevision.objects.filter(
        storyid_id=story.storyid,
        status="Published",
        revisionnum__lte=revision.revisionnum,
    ).count()

    latest_version_num = version_num
    if is_historical:
        latest_version_num = StoryRevision.objects.filter(
            storyid_id=story.storyid,
            status="Published",
            revisionnum__lte=published_revision.revisionnum,
        ).count()

    # Retrieve the source articles associated with the
    # selected revision, including publisher information.
    framing_order = ("left",
                     "lean left",
                     "center",
                     "lean right",
                     "right",
                     "positive bias",
                     "neutral",
                     "negative bias",
                     "unclear")
    sources = RevisionArticle.objects.filter(
        storyid_id=story.storyid,
        revisionnum=revision.revisionnum,
    ).select_related(
        "articleid",
        "articleid__publisherid",
    ).alias(
        framing=Lower(Trim("articleid__biascategory")),
    ).annotate(
        framing_group=Case(
            *(When(framing=rating, then=Value(rating)) for rating in framing_order),
            default=Value("unclassified"),
        ),
    ).order_by(
        Case(
            *(When(framing=rating, then=index) for index, rating in enumerate(framing_order)),
            default=len(framing_order),
        ),
        "articleid_id",
    )

    # All revisions share the story's assignments. Fetch both kinds in one join.
    groups = {Tag.Type.TOPIC: [], Tag.Type.TAG: []}
    for kind, name in story.tag_links.values_list("tagid__type", "tagid__name"):
        if name and name.strip():
            groups[kind].append(name.strip())
    for names in groups.values():
        names.sort(key=lambda name: (name.casefold(), name))

    # Only authenticated users can bookmark stories.
    can_bookmark = request.user.is_authenticated

    # Determine whether the current user has bookmarked this story.
    bookmarked = False

    if can_bookmark:
        bookmarked = is_bookmarked(request.user, story.storyid)

    return render(request, "stories/detail.html", {
        "story": story,
        "topics": groups[Tag.Type.TOPIC],
        "tags": groups[Tag.Type.TAG],
        "revision": revision,
        "sources": sources,
        "is_historical": is_historical,
        "version_num": version_num,
        "latest_version_num": latest_version_num,
        "can_bookmark": can_bookmark,
        "bookmarked": bookmarked,
        **(_collection_settings() if can_bookmark else {}),
    })


def story_history(request, story_id):
    """
    Display the publication history of a publicly accessible story.
    """

    story, published_revision = _public_story(story_id)

    # Retrieve published revisions in chronological revision order.
    revisions = list(
        StoryRevision.objects.filter(
            storyid_id=story.storyid,
            status="Published",
        ).annotate(source_count=_revision_source_count()).order_by("revisionnum")
    )

    # Assign sequential public version numbers.
    for version_num, revision in enumerate(revisions, start=1):
        revision.version_num = version_num

    # Reverse the list so the newest version appears first.
    revisions.reverse()

    # Pass the story and its published revisions to the template.
    return render(request, "stories/history.html", {
        "story": story,
        "published_revision": published_revision,
        "revisions": revisions,
    })

