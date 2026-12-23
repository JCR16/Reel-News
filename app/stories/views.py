# Source Attribution
# Reel News team: Builds the public feed, saved feed, story detail, and published revision history.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE


from django.contrib.auth.views import redirect_to_login
from django.db import InterfaceError, OperationalError
from django.db.models import Case, Count, Exists, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce, Lower, Trim
from django.shortcuts import render, get_object_or_404
from .models import Story, StoryRevision, RevisionArticle
from accounts.services.bookmark_manager import get_bookmarks, is_bookmarked


def feed(request):
    saved_only = request.GET.get("filter") == "saved"
    try:
        if saved_only and not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        stories = _load_feed_stories(request, saved_only=saved_only)
    except (OperationalError, InterfaceError):
        return render(request, "stories/feed.html", {"feed_unavailable": True}, status=503)

    context = {"stories": stories}
    if saved_only:
        context["saved_only"] = True
    return render(request, "stories/feed.html", context)


def _revision_source_count():
    source_counts = RevisionArticle.objects.filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum=OuterRef("revisionnum"),
    ).order_by().values("storyid_id").annotate(total=Count("*")).values("total")
    return Coalesce(Subquery(source_counts), 0)


def _load_feed_stories(request, *, saved_only=False):
    bookmarked_ids = set()
    if saved_only:
        # The bookmark service includes publicly accessible archived stories
        # and orders bookmarks from newest to oldest.
        story_entries = (
            (bookmark.storyid, bookmark.datecreated)
            for bookmark in get_bookmarks(request.user)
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
    source_count = _revision_source_count()
    earlier_publications = StoryRevision.objects.all().filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum__lt=OuterRef("revisionnum"),
        status="Published",
    )

    for story, saved_date in story_entries:

        # Retrieve the published revision, even if a newer
        # working revision exists.
        revision = StoryRevision.objects.filter(
            storyid_id=story.storyid,
            revisionnum=story.publishedrevisionnum,
            status="Published",
        ).annotate(
            source_count=source_count,
            is_updated=Exists(earlier_publications),
        ).first()

        # Skip stories without a valid published revision.
        if revision is None:
            continue

        entry = {
            "id": story.storyid,
            "headline": revision.headline,
            "summary": revision.summary,
            "image": story.imageurl,
            "source_count": revision.source_count,
            "revision_date": revision.datecreated,
            "is_updated": revision.is_updated,

            # Whether the user has already bookmarked this story.
            "bookmarked": saved_only or story.storyid in bookmarked_ids,

            # All stories reaching this point are publicly
            # available, so only authentication is required.
            "can_bookmark": request.user.is_authenticated,
        }
        if saved_only:
            entry["saved_date"] = saved_date
        results.append(entry)

    if not saved_only:
        results.sort(
            key=lambda entry: (entry["revision_date"] is not None, entry["revision_date"]),
            reverse=True,
        )

    return results



def story_detail(request, story_id, revision_num=None):
    # Only published and archived stories with a published
    # revision are publicly accessible.
    story = get_object_or_404(
        Story,
        storyid=story_id,
        status__in=("Published", "Archived"),
        publishedrevisionnum__isnull=False,
    )

    # Retrieve the currently published revision.
    # This also verifies that the published pointer is valid.
    published_revision = get_object_or_404(
        StoryRevision,
        storyid_id=story.storyid,
        revisionnum=story.publishedrevisionnum,
        status="Published",
    )

    # If no specific revision was requested, display the
    # currently published revision.
    if revision_num is None or revision_num == story.publishedrevisionnum:
        revision = published_revision

    else:
        # Retrieve the requested historical revision.
        # Only published revisions are publicly accessible.
        revision = get_object_or_404(
            StoryRevision,
            storyid_id=story.storyid,
            revisionnum=revision_num,
            status="Published",
        )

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

    # Tags belong to the story across all published versions. Fetch names in one join.
    names = story.tag_links.values_list("tagid__name", flat=True)
    tags = sorted(
        (name.strip() for name in names if name and name.strip()),
        key=lambda name: (name.casefold(), name),
    )

    # Only authenticated users can bookmark stories.
    can_bookmark = request.user.is_authenticated

    # Determine whether the current user has bookmarked this story.
    bookmarked = False

    if can_bookmark:
        bookmarked = is_bookmarked(request.user, story.storyid)

    return render(request, "stories/detail.html", {
        "story": story,
        "tags": tags,
        "revision": revision,
        "sources": sources,
        "is_historical": is_historical,
        "version_num": version_num,
        "latest_version_num": latest_version_num,
        "can_bookmark": can_bookmark,
        "bookmarked": bookmarked,
    })


def story_history(request, story_id):
    """
    Display the publication history of a publicly accessible story.
    """

    # Only published and archived stories with a published
    # revision have a publicly accessible history.
    story = get_object_or_404(
        Story,
        storyid=story_id,
        status__in=("Published", "Archived"),
        publishedrevisionnum__isnull=False,
    )

    # Verify that the story has a valid published revision.
    published_revision = get_object_or_404(
        StoryRevision,
        storyid_id=story.storyid,
        revisionnum=story.publishedrevisionnum,
        status="Published",
    )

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

