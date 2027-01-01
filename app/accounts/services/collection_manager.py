"""Owner-scoped operations on collections of bookmarked stories."""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import DEFAULT_DB_ALIAS, transaction
from django.db.models import Count, F, OuterRef, Subquery, Window
from django.db.models.functions import RowNumber, Trim

from accounts.models import Collection, CollectionBookmark
from accounts.services.bookmark_manager import ensure_bookmark
from stories.models import Story
from stories.services.story_images import collection_thumbnail, public_image


class CollectionResourceNotFound(ValidationError):
    """The requested collection, story, or membership does not exist."""


class CollectionNotFound(CollectionResourceNotFound):
    """Intentionally indistinguishable from a collection owned by another user."""


class CollectionConflict(ValidationError):
    """A name, membership, or capacity conflict."""


# Editing limits are narrower than the storage columns for legacy collections.
COLLECTION_FIELD_LIMITS = {"name": 30, "description": 60}
_UNSET = object()


def _database(user):
    if not getattr(user, "is_authenticated", False) or user.pk is None or user._state.adding:
        raise ValidationError("Authentication is required.", code="authentication_required")
    return user._state.db or DEFAULT_DB_ALIAS


def _validate_id(field, value):
    if type(value) is not int or not 1 <= value <= 2_147_483_647:
        raise ValidationError({field: "Enter a valid positive integer ID."})


def _clean(field, value):
    if field == "description" and value is None:
        return None
    if not isinstance(value, str) or "\x00" in value:
        raise ValidationError({field: "Enter valid text."})
    value = value.strip()
    if not value and field == "name":
        raise ValidationError({"name": "Collection name cannot be empty."})
    limit = COLLECTION_FIELD_LIMITS[field]
    if len(value) > limit:
        raise ValidationError({field: f"Use at most {limit} characters."})
    return value or None


def _owned(user, db):
    return Collection.objects.using(db).filter(userid_id=user.pk)


def _lookup(collections, collection_id):
    if type(collection_id) is not int or not 1 <= collection_id <= 2_147_483_647:
        raise CollectionNotFound("Collection not found.", code="not_found")
    try:
        return collections.get(pk=collection_id)
    except Collection.DoesNotExist:
        raise CollectionNotFound("Collection not found.", code="not_found") from None


def _locked_collection(user, db, collection_id):
    return _lookup(_owned(user, db).select_for_update(), collection_id)


def _lock_owner(user, db):
    # A stable lock even when the user has no collections yet. All name
    # changes and collection-count checks take this lock before reading.
    users = get_user_model().objects.using(db).select_for_update(no_key=True)
    if not users.filter(pk=user.pk).exists():
        raise ValidationError("User no longer exists.", code="missing_user")


def _check_name(collections, name):
    folded = name.casefold()
    names = collections.values_list("name", flat=True)
    if any(existing.strip().casefold() == folded for existing in names):
        raise CollectionConflict({"name": "A collection with this name already exists."})


def get_collections(user):
    """Return the user's collections with story_count, most recently changed first."""
    return _owned(user, _database(user)).annotate(
        story_count=Count("memberships__storyid"),
    ).order_by("-updatedat", "collectionid")


def get_collection_previews(user, *, secure=False):
    """Rank usable published images across the owner's collections in one query."""
    order = ("-addedat", "storyid")
    candidates = CollectionBookmark.objects.using(_database(user)).filter(
        userid=user.pk,
        bookmark__storyid__status__in=("Published", "Archived"),
        bookmark__storyid__publishedrevisionnum__isnull=False,
    ).annotate(image=Trim("bookmark__storyid__imageurl")).filter(
        image__istartswith="https://" if secure else "http",
    ).order_by("collectionid", *order)
    ranked = candidates.annotate(position=Window(
        RowNumber(), partition_by=[F("collectionid")], order_by=order,
    ))
    previews = {}
    invalid = set()

    def collect(rows):
        for collection_id, url in rows.values_list("collectionid", "image"):
            images = previews.setdefault(collection_id, [])
            if len(images) == 3:
                continue
            if public_image(url, secure):
                images.append(collection_thumbnail(url))
            else:
                invalid.add(collection_id)

    collect(ranked.filter(position__lte=3))
    # Malformed legacy URLs can pass the SQL prefix check. Backfill all
    # affected collections together, never issuing a query per collection.
    if invalid:
        collect(ranked.filter(collectionid__in=invalid, position__gt=3))
    return previews


def get_collection_story_ids(user):
    """Index this owner's membership IDs without loading story content."""
    memberships = CollectionBookmark.objects.using(_database(user)).filter(userid=user.pk)
    by_collection = {}
    for collection_id, story_id in memberships.values_list("collectionid", "storyid"):
        by_collection.setdefault(collection_id, []).append(story_id)
    return by_collection


def get_collection(user, collection_id):
    """Return one owned collection with the same count as the list view."""
    return _lookup(get_collections(user), collection_id)


def create_collection(user, name, description=None):
    db = _database(user)
    name = _clean("name", name)
    description = _clean("description", description)
    with transaction.atomic(using=db):
        _lock_owner(user, db)
        collections = _owned(user, db)
        _check_name(collections, name)
        if collections.count() >= settings.COLLECTION_LIMIT:
            raise CollectionConflict({"limit": f"You can have at most {settings.COLLECTION_LIMIT} collections."})
        return collections.create(userid_id=user.pk, name=name, description=description)


def update_collection(user, collection_id, *, name=_UNSET, description=_UNSET):
    db = _database(user)
    with transaction.atomic(using=db):
        _lock_owner(user, db)
        collection = _locked_collection(user, db, collection_id)
        if name is _UNSET and description is _UNSET:
            raise ValidationError("Provide a name or description to update.")
        changes = []
        if name is not _UNSET and name != collection.name:
            name = _clean("name", name)
            if name != collection.name:
                _check_name(_owned(user, db).exclude(pk=collection_id), name)
                collection.name = name
                changes.append("name")
        if description is not _UNSET and description != collection.description:
            description = _clean("description", description)
            if description != collection.description:
                collection.description = description
                changes.append("description")
        if changes:
            collection.save(using=db, update_fields=[*changes, "updatedat"])
        return collection


def rename_collection(user, collection_id, name):
    return update_collection(user, collection_id, name=name)


def delete_collection(user, collection_id):
    db = _database(user)
    with transaction.atomic(using=db):
        _locked_collection(user, db, collection_id).delete(using=db)


def _memberships(user, db, collection_id):
    return CollectionBookmark.objects.using(db).filter(collectionid=collection_id, userid=user.pk)


def get_collection_stories(user, collection_id):
    """Return publicly accessible Story objects in membership order, newest first."""
    db = _database(user)
    _lookup(_owned(user, db), collection_id)
    memberships = _memberships(user, db, collection_id)
    return Story.objects.using(db).filter(
        pk__in=memberships.values("storyid"),
        status__in=("Published", "Archived"),
        publishedrevisionnum__isnull=False,
    ).annotate(
        addedat=Subquery(memberships.filter(storyid=OuterRef("pk")).values("addedat")),
    ).order_by("-addedat", "pk")


def add_story_to_collection(user, collection_id, story_id):
    db = _database(user)
    with transaction.atomic(using=db):
        # Serialize additions before checking either membership or remaining space.
        collection = _locked_collection(user, db, collection_id)
        _validate_id("story_id", story_id)
        memberships = _memberships(user, db, collection_id)
        if memberships.filter(storyid=story_id).exists():
            raise CollectionConflict({"story_id": "This story is already in the collection."})
        if memberships.count() >= settings.COLLECTION_STORY_LIMIT:
            raise CollectionConflict({
                "limit": f"A collection can contain at most {settings.COLLECTION_STORY_LIMIT} stories.",
            })
        try:
            ensure_bookmark(user, story_id, using=db)
        except Story.DoesNotExist:
            raise CollectionResourceNotFound({"story_id": "Story not found."}) from None
        except ValueError as error:
            raise ValidationError({"story_id": str(error)}) from error
        membership = memberships.create(collectionid=collection_id, userid=user.pk, storyid=story_id)
        collection.save(using=db, update_fields=["updatedat"])
        return membership


def remove_story_from_collection(user, collection_id, story_id):
    db = _database(user)
    with transaction.atomic(using=db):
        collection = _locked_collection(user, db, collection_id)
        _validate_id("story_id", story_id)
        deleted, _ = _memberships(user, db, collection_id).filter(storyid=story_id).delete()
        if not deleted:
            raise CollectionResourceNotFound({"story_id": "This story is not in the collection."})
        collection.save(using=db, update_fields=["updatedat"])
