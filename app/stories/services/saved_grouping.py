"""Build sections from the already sorted, accessible saved results."""

from collections import defaultdict

from django.db.models import OuterRef, Subquery
from django.utils import timezone
from django.utils.formats import date_format

from stories.models import Story, StoryRevision, StoryTag, Tag


GROUP_OPTIONS = {
    "": "None",
    "topic": "Topic",
    "tag": "Tag",
    "publication_date": "Publication date",
    "last_updated": "Last updated",
    "date_saved": "Date saved",
    "status": "Story status",
}


COLLECTION_GROUP_OPTIONS = {**GROUP_OPTIONS, "date_added": "Date added"}


def _month(value):
    if not value:
        return None
    if timezone.is_aware(value):
        value = timezone.localtime(value)
    return value.date().replace(day=1)


def group_saved_stories(stories, key, filter_choices):
    if not key or not stories:
        return []

    ids = [story["id"] for story in stories]
    memberships = defaultdict(set)
    labels = {}
    if key in (Tag.Type.TOPIC, Tag.Type.TAG):
        # Preserve the existing single bucket per name. Pick its ID from all
        # choices so that filtering out a story cannot change the bucket ID.
        canonical = {}
        for choice in filter_choices[key]:
            name = choice["name"]
            canonical[name] = min(choice["id"], canonical.get(name, choice["id"]))
        assignments = StoryTag.objects.filter(
            storyid_id__in=ids, tagid__type=key,
        ).values_list("storyid_id", "tagid__name")
        for story_id, name in assignments:
            name = (name or "").strip()
            if name in canonical:
                tag_id = canonical[name]
                labels[tag_id] = name
                memberships[story_id].add(tag_id)
    elif key == "status":
        labels = {"Published": "Active", "Archived": "Archived"}
        for story in stories:
            status = story["status"]
            if status in labels:
                memberships[story["id"]].add(status)
    elif key == "publication_date":
        first = StoryRevision.objects.filter(
            storyid_id=OuterRef("storyid"), status="Published",
        ).order_by("revisionnum").values("datecreated")[:1]
        dates = Story.objects.filter(pk__in=ids).values_list("storyid", Subquery(first))
        for story_id, value in dates:
            memberships[story_id].add(_month(value))
    else:
        field = {"last_updated": "revision_date", "date_saved": "saved_date", "date_added": "added_date"}[key]
        for story in stories:
            memberships[story["id"]].add(_month(story[field]))

    buckets = defaultdict(list)
    for story in stories:
        for bucket in memberships[story["id"]] or {None}:
            buckets[bucket].append(story)

    missing = buckets.pop(None, [])
    if key in ("publication_date", "last_updated", "date_saved", "date_added"):
        groups = [
            {"id": month.strftime("%Y-%m"), "name": date_format(month, "F Y"), "stories": buckets[month]}
            for month in sorted(buckets, reverse=True)
        ]
    else:
        groups = [
            {"id": identifier, "name": labels[identifier], "stories": buckets[identifier]}
            for identifier in sorted(buckets, key=lambda i: (labels[i].casefold(), labels[i], i))
        ]
    if missing:
        groups.append({"id": "missing", "name": "Uncategorized", "stories": missing})
    return groups
