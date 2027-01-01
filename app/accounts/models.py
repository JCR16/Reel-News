# Source Attribution
# Reel News team: Maps saved-story relationships between users and stories.
# Integration: Django (BSD-3-Clause), https://github.com/django/django/blob/main/LICENSE

from django.conf import settings
from django.db import models
from django.db.models.functions import Now
from django.db.models.signals import pre_delete
from django.dispatch import receiver


class Bookmark(models.Model):
    """
    Represents a story saved by an authenticated user.

    Bookmarks reference stories rather than individual revisions,
    allowing them to persist across editorial updates.
    """

    # Prevent duplicate bookmarks for the same user and story.
    pk = models.CompositePrimaryKey("userid", "storyid")

    # Identify the user who saved the story.
    userid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_column="userID",
        related_name="bookmarks",
    )

    # Identify the saved story.
    storyid = models.ForeignKey(
        "stories.Story",
        on_delete=models.CASCADE,
        db_column="storyID",
        related_name="bookmarks",
    )

    # Record when the bookmark was created.
    datecreated = models.DateTimeField(
        auto_now_add=True,
        db_column="dateCreated",
    )

    class Meta:
        managed = False
        db_table = "bookmark"

    def __str__(self):
        return f"User {self.userid_id} - Story {self.storyid_id}"


class Collection(models.Model):
    collectionid = models.AutoField(primary_key=True, db_column="collectionID")
    userid = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE,
        db_column="userID", related_name="collections",
    )
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=255, blank=True, null=True)
    createdat = models.DateTimeField(auto_now_add=True, db_column="createdAt")
    updatedat = models.DateTimeField(auto_now=True, db_column="updatedAt")

    class Meta:
        managed = False
        db_table = "collection"

    def __str__(self):
        return self.name


class CollectionBookmark(models.Model):
    pk = models.CompositePrimaryKey("collectionid", "storyid")
    collectionid = models.IntegerField(db_column="collectionID")
    userid = models.IntegerField(db_column="userID")
    storyid = models.IntegerField(db_column="storyID")
    addedat = models.DateTimeField(auto_now_add=True, db_column="addedAt")

    # The two existing composite foreign keys share userID. ForeignObject
    # describes the joins without introducing surrogate keys or extra columns.
    collection = models.ForeignObject(
        Collection, on_delete=models.CASCADE, related_name="memberships",
        from_fields=("collectionid", "userid"), to_fields=("collectionid", "userid"),
    )
    bookmark = models.ForeignObject(
        Bookmark, on_delete=models.CASCADE, related_name="collection_memberships",
        from_fields=("userid", "storyid"), to_fields=("userid", "storyid"),
    )

    class Meta:
        managed = False
        db_table = "collectionbookmark"


@receiver(pre_delete, sender=Bookmark)
def touch_collections_before_unbookmark(sender, instance, using, **kwargs):
    # The membership rows disappear during cascading deletion.
    ids = CollectionBookmark.objects.using(using).filter(
        userid=instance.userid_id, storyid=instance.storyid_id,
    ).values("collectionid")
    Collection.objects.using(using).filter(userid_id=instance.userid_id, pk__in=ids).update(updatedat=Now())


class SavedFilterSet(models.Model):
    filtersetid = models.AutoField(
        db_column="filterSetID",
        primary_key=True,
    )
    userid = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        db_column="userID",
        related_name="saved_filter_sets",
    )
    name = models.CharField(max_length=80)
    description = models.CharField(max_length=255, blank=True, null=True)
    configuration = models.JSONField()
    createdat = models.DateTimeField(
        auto_now_add=True,
        db_column="createdAt",
    )
    updatedat = models.DateTimeField(
        auto_now=True,
        db_column="updatedAt",
    )

    class Meta:
        managed = False
        db_table = "savedfilterset"

    def __str__(self):
        return self.name
