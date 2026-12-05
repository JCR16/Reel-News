
from django.db import InterfaceError, OperationalError
from django.db.models import Case, Count, Exists, OuterRef, Subquery, Value, When
from django.db.models.functions import Coalesce, Lower, Trim
from django.shortcuts import render, get_object_or_404
from .models import Story, StoryRevision, RevisionArticle
from accounts.services.bookmark_manager import get_bookmarks, is_bookmarked

def feed(request):
    try:
        stories = _load_feed_stories(request)
    except (OperationalError, InterfaceError):
        return render(request, "stories/feed.html", {"feed_unavailable": True}, status=503)

    return render(request, "stories/feed.html", {"stories": stories})


def _revision_source_count():
    source_counts = RevisionArticle.objects.filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum=OuterRef("revisionnum"),
    ).order_by().values("storyid_id").annotate(total=Count("*")).values("total")
    return Coalesce(Subquery(source_counts), 0)


def _load_feed_stories(request):
    # Only published stories with a published revision
    # should appear in the public feed.
    stories = Story.objects.filter(
        status="Published",
        publishedrevisionnum__isnull=False,
    ).order_by("storyid")

    results = []
    source_count = _revision_source_count()
    earlier_publications = StoryRevision.objects.all().filter(
        storyid_id=OuterRef("storyid_id"),
        revisionnum__lt=OuterRef("revisionnum"),
        status="Published",
    )

    # Retrieve the authenticated user's bookmarked story IDs.
    # Anonymous users start with an empty set.
    bookmarked_ids = set()

    if request.user.is_authenticated:
        bookmarked_ids = set(
            get_bookmarks(request.user).values_list(
                "storyid_id", flat=True
            )
        )

    for story in stories:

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

        results.append({
            "id": story.storyid,
            "headline": revision.headline,
            "summary": revision.summary,
            "image": story.imageurl,
            "source_count": revision.source_count,
            "revision_date": revision.datecreated,
            "is_updated": revision.is_updated,

            # Whether the user has already bookmarked this story.
            "bookmarked": story.storyid in bookmarked_ids,

            # All stories reaching this point are publicly
            # available, so only authentication is required.
            "can_bookmark": request.user.is_authenticated,
        })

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
    framing_order = ("left", "lean left", "center", "lean right", "right", "unclear")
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

    # Only authenticated users can bookmark stories.
    can_bookmark = request.user.is_authenticated

    # Determine whether the current user has bookmarked this story.
    bookmarked = False

    if can_bookmark:
        bookmarked = is_bookmarked(request.user, story.storyid)

    return render(request, "stories/detail.html", {
        "story": story,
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

