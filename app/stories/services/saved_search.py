"""Search and filter helpers for a user's accessible saved stories."""

import calendar
from datetime import datetime, time, timedelta

from django.db.models import Exists, OuterRef, Q, Subquery
from django.utils import timezone

from stories.models import RevisionArticle, StoryRevision, StoryTag, Tag

DATE_FILTER_OPTIONS = (
    ("any", "Any time"),
    ("24h", "Past 24 hours"),
    ("week", "Past week"),
    ("month", "Past month"),
    ("year", "Past year"),
    ("custom", "Custom range"),
)

DATE_FILTERS = {
    "publication_date": {"label": "Published"},
    "last_updated": {"label": "Last updated"},
    "date_saved": {"label": "Saved"},
}
COLLECTION_DATE_FILTERS = {**DATE_FILTERS, "date_added": {"label": "Date added"}}
DATE_FILTER_LABELS = dict(DATE_FILTER_OPTIONS)

STORY_STATUS_OPTIONS = (
    ("all", "All stories", "Include active and archived stories"),
    ("active", "Active", "Stories that are currently published"),
    ("archived", "Archived", "Previously published, archived stories"),
)
STORY_STATUS_LABELS = {value: label for value, label, _ in STORY_STATUS_OPTIONS}
STORY_STATUS_VALUES = {
    "active": "Published",
    "archived": "Archived",
}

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


def saved_story_status_state(params):
    """Parse Saved Stories' public lifecycle status filter."""
    value = params.get("story_status", "all")
    if value not in STORY_STATUS_LABELS:
        value = "all"
    return {
        "value": value,
        "label": STORY_STATUS_LABELS[value],
        "active": value != "all",
    }


def filter_stories_by_status(stories, status):
    """Filter bookmarks by the story's public lifecycle, not its working revision."""
    public_status = STORY_STATUS_VALUES.get(status)
    if public_status:
        stories = stories.filter(storyid__status=public_status)
    return stories


def _subtract_calendar_months(value, months):
    month_index = value.month - 1 - months
    year = value.year + month_index // 12
    month = month_index % 12 + 1
    day = min(value.day, calendar.monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def _parse_iso_date(value):
    if not value:
        return None
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return parsed if parsed.isoformat() == value else None


def _custom_date_summary(start, end):
    return (
        f"{start:%b} {start.day}, {start.year} – "
        f"{end:%b} {end.day}, {end.year}"
    )


def saved_date_filter_state(params, *, now=None, categories=DATE_FILTERS):
    """Parse Saved Stories date state and return display state plus active bounds."""
    now = now or timezone.now()
    local_now = timezone.localtime(now)
    current_timezone = timezone.get_current_timezone()
    states = {}
    ranges = {}

    for key in categories:
        period = params.get(key, "any")
        if period not in DATE_FILTER_LABELS:
            period = "any"
        start_value = params.get(f"{key}_from", "")
        end_value = params.get(f"{key}_to", "")
        state = {
            "period": period,
            "from": start_value,
            "to": end_value,
            "label": categories[key]["label"],
            "summary": DATE_FILTER_LABELS[period],
            "active": False,
            "error": "",
        }

        if period == "24h":
            ranges[key] = (now - timedelta(hours=24), now, True)
        elif period == "week":
            ranges[key] = (local_now - timedelta(days=7), local_now, True)
        elif period == "month":
            ranges[key] = (_subtract_calendar_months(local_now, 1), local_now, True)
        elif period == "year":
            ranges[key] = (_subtract_calendar_months(local_now, 12), local_now, True)
        elif period == "custom":
            start_date = _parse_iso_date(start_value)
            end_date = _parse_iso_date(end_value)
            if not start_value or not end_value:
                state["error"] = "Choose both a start and end date."
            elif not start_date or not end_date:
                state["error"] = "Choose valid dates."
            elif start_date > end_date:
                state["error"] = "The end date must be on or after the start date."
            else:
                # Interpret dates in Django's active timezone and make the end exclusive.
                start = timezone.make_aware(
                    datetime.combine(start_date, time.min), current_timezone,
                )
                end_exclusive = timezone.make_aware(
                    datetime.combine(end_date + timedelta(days=1), time.min),
                    current_timezone,
                )
                ranges[key] = (start, end_exclusive, False)
                state["summary"] = _custom_date_summary(start_date, end_date)

        state["active"] = key in ranges
        states[key] = state

    return states, ranges


def _filter_date_range(queryset, field, date_range):
    start, end, include_end = date_range
    end_lookup = "lte" if include_end else "lt"
    return queryset.filter(**{
        f"{field}__gte": start,
        f"{field}__{end_lookup}": end,
    })


def filter_stories_by_dates(
    stories,
    *,
    date_ranges,
    story_id_field="storyid_id",
    published_revision_field="storyid__publishedrevisionnum",
    saved_date_field="datecreated",
):
    """Apply date bounds; field paths allow reuse with Story and Bookmark querysets."""
    if "publication_date" in date_ranges:
        # A story's first published revision marks publication, not its draft creation.
        original_publication = StoryRevision.objects.filter(
            storyid_id=OuterRef(story_id_field),
            status="Published",
        ).order_by("revisionnum").values("datecreated")[:1]
        stories = stories.annotate(
            _filter_original_publication=Subquery(original_publication),
        )
        stories = _filter_date_range(
            stories, "_filter_original_publication", date_ranges["publication_date"],
        )

    if "last_updated" in date_ranges:
        # The published pointer excludes newer Draft or Rejected editorial revisions.
        latest_published_revision = StoryRevision.objects.filter(
            storyid_id=OuterRef(story_id_field),
            revisionnum=OuterRef(published_revision_field),
            status="Published",
        ).order_by().values("datecreated")[:1]
        stories = stories.annotate(
            _filter_last_published_update=Subquery(latest_published_revision),
        )
        stories = _filter_date_range(
            stories, "_filter_last_published_update", date_ranges["last_updated"],
        )

    if "date_saved" in date_ranges and saved_date_field:
        stories = _filter_date_range(
            stories, saved_date_field, date_ranges["date_saved"],
        )
    if "date_added" in date_ranges:
        stories = _filter_date_range(stories, "addedat", date_ranges["date_added"])
    return stories
