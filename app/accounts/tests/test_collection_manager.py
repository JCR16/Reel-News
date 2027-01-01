from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.db import IntegrityError, connections, router
from django.db.utils import ConnectionHandler
from django.test import SimpleTestCase, override_settings
from django.utils import timezone

from accounts.models import Bookmark, Collection, CollectionBookmark
from accounts.services import collection_manager as collections
from accounts.services.bookmark_manager import unbookmark_story
from stories.models import Story


class CollectionTestCase(SimpleTestCase):
    def setUp(self):
        alias = "collection_tests"
        db = ConnectionHandler({
            "default": {},
            alias: {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        })[alias]
        connections[alias] = db
        self.addCleanup(connections.__delitem__, alias)
        self.addCleanup(db.close)
        with db.schema_editor() as editor:
            for model in (get_user_model(), Story, Bookmark, Collection, CollectionBookmark):
                editor.create_model(model)
        for operation in ("db_for_read", "db_for_write"):
            self.enterContext(patch.object(router, operation, return_value=alias))
        self.user = get_user_model().objects.create(username="reader")
        self.other = get_user_model().objects.create(username="other")
        self.story = Story.objects.create(status="Published", publishedrevisionnum=1)
        self.archive = Story.objects.create(status="Archived", publishedrevisionnum=1)
        self.collection = collections.create_collection(self.user, "  News  ", "  Read later  ")
        self.cid = self.collection.pk


class CollectionManagerTests(CollectionTestCase):
    def test_unmanaged_mappings(self):
        for model, table, columns in (
            (Collection, "collection", ["collectionID", "userID", "name", "description", "createdAt", "updatedAt"]),
            (CollectionBookmark, "collectionbookmark", ["collectionID", "userID", "storyID", "addedAt"]),
        ):
            self.assertFalse(model._meta.managed)
            self.assertEqual(model._meta.db_table, table)
            self.assertEqual([field.column for field in model._meta.concrete_fields], columns)
        self.assertEqual(CollectionBookmark._meta.pk.field_names, ("collectionid", "storyid"))

    def test_limit_queries_follow_their_parent_row_locks_inside_transactions(self):
        # Inspect the lock SQL Django would otherwise omit on SQLite. Strip
        # just the lock clauses before handing each statement to SQLite.
        db = connections[self.user._state.db]
        statements = []

        def capture(execute, sql, params, many, context):
            if sql.startswith(("SELECT", "INSERT")):
                self.assertTrue(db.in_atomic_block)
                statements.append(sql)
            sql = sql.removesuffix(" FOR NO KEY UPDATE").removesuffix(" FOR UPDATE")
            return execute(sql, params, many, context)

        with (
            patch.object(db.features, "has_select_for_update", True),
            patch.object(db.features, "has_select_for_no_key_update", True),
            db.execute_wrapper(capture),
        ):
            collection = collections.create_collection(self.user, "Science")
            self.assertIn('FROM "auth_user"', statements[0])
            self.assertTrue(statements[0].endswith(" FOR NO KEY UPDATE"))
            self.assertTrue(any("COUNT(" in sql for sql in statements[1:-1]))
            self.assertIn('INSERT INTO "collection"', statements[-1])
            statements.clear()
            collections.add_story_to_collection(self.user, collection.pk, self.story.pk)
            self.assertIn('FROM "collection"', statements[0])
            self.assertTrue(statements[0].endswith(" FOR UPDATE"))
            self.assertTrue(any("COUNT(" in sql for sql in statements[1:-1]))
            self.assertIn('INSERT INTO "collectionbookmark"', statements[-1])

    def test_metadata_trimming_partial_updates_and_counts(self):
        self.assertEqual((self.collection.name, self.collection.description), ("News", "Read later"))
        self.assertEqual(collections.get_collections(self.user).get().story_count, 0)
        renamed = collections.rename_collection(self.user, self.cid, "  NEWS ")
        self.assertEqual((renamed.name, renamed.description), ("NEWS", "Read later"))
        updated = collections.update_collection(self.user, self.cid, description="   ")
        self.assertIsNone(updated.description)
        self.assertEqual(updated.name, "NEWS")
        self.assertEqual(updated.createdat, self.collection.createdat)
        unchanged = collections.update_collection(self.user, self.cid, name=" NEWS ", description=None)
        self.assertEqual(unchanged.updatedat, updated.updatedat)
        collections.add_story_to_collection(self.user, self.cid, self.story.pk)
        collections.add_story_to_collection(self.user, self.cid, self.archive.pk)
        self.assertEqual(collections.get_collections(self.user).get().story_count, 2)
        self.assertCountEqual(collections.get_collection_stories(self.user, self.cid), [self.story, self.archive])

    def test_names_are_unique_only_within_owner(self):
        other = collections.create_collection(self.other, "news")
        self.assertEqual(list(collections.get_collections(self.other)), [other])
        with self.assertRaisesMessage(ValidationError, "already exists"):
            collections.create_collection(self.user, " nEwS ")
        second = collections.create_collection(self.user, "Straße")
        with self.assertRaisesMessage(ValidationError, "already exists"):
            collections.rename_collection(self.user, self.cid, "STRASSE")
        self.assertEqual(second.name, "Straße")

    def test_metadata_limits_and_legacy_edits(self):
        current = collections.create_collection(self.user, "n" * 30, "d" * 60)
        self.assertEqual((len(current.name), len(current.description)), (30, 60))
        legacy = Collection.objects.create(userid=self.user, name="n" * 80, description="d" * 255)
        with self.assertRaises(ValidationError):
            collections.rename_collection(self.user, legacy.pk, "x" * 31)
        updated = collections.update_collection(self.user, legacy.pk, name=legacy.name, description="New")
        self.assertEqual(updated.name, "n" * 80)
        Collection.objects.filter(pk=legacy.pk).update(description=legacy.description)
        updated = collections.update_collection(self.user, legacy.pk, name="Short", description=legacy.description)
        self.assertEqual(updated.description, "d" * 255)

    def test_invalid_metadata_and_ids(self):
        for name in ("", "  ", None, 12, "a" * 31, "a\x00b"):
            with self.subTest(name=name), self.assertRaises(ValidationError):
                collections.create_collection(self.user, name)
        for description in (3, "x" * 61, "a\x00b"):
            with self.subTest(description=description), self.assertRaises(ValidationError):
                collections.update_collection(self.user, self.cid, description=description)
        for invalid in (None, True, 0, -1, 2**31):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                collections.add_story_to_collection(self.user, self.cid, invalid)
        with self.assertRaises(ValidationError):
            collections.get_collections(AnonymousUser())

    def test_foreign_collection_is_indistinguishable_from_missing(self):
        collections.add_story_to_collection(self.user, self.cid, self.story.pk)
        self.assertFalse(collections.get_collections(self.other).exists())
        for operation, args in (
            (collections.rename_collection, ("Renamed",)),
            (collections.update_collection, ()),
            (collections.get_collection_stories, ()),
            (collections.add_story_to_collection, (self.archive.pk,)),
            (collections.remove_story_from_collection, (self.story.pk,)),
            (collections.delete_collection, ()),
        ):
            with self.subTest(operation=operation), self.assertRaises(collections.CollectionNotFound):
                operation(self.other, self.cid, *args)
        self.assertFalse(Bookmark.objects.filter(userid=self.other).exists())
        self.assertEqual(collections.get_collections(self.user).get().story_count, 1)

    @override_settings(COLLECTION_LIMIT=1, COLLECTION_STORY_LIMIT=1)
    def test_limits_duplicates_and_reusing_freed_capacity(self):
        with self.assertRaisesMessage(ValidationError, "at most 1"):
            collections.create_collection(self.user, "More")
        collections.create_collection(self.other, "Other")
        membership = collections.add_story_to_collection(self.user, self.cid, self.story.pk)
        self.assertEqual(membership.pk, (self.cid, self.story.pk))
        self.assertEqual(membership.bookmark.pk, (self.user.pk, self.story.pk))
        self.assertEqual(membership.collection, self.collection)
        with self.assertRaisesMessage(ValidationError, "already in"):
            collections.add_story_to_collection(self.user, self.cid, self.story.pk)
        with self.assertRaisesMessage(ValidationError, "at most 1"):
            collections.add_story_to_collection(self.user, self.cid, self.archive.pk)
        self.assertFalse(Bookmark.objects.filter(storyid=self.archive).exists())
        collections.remove_story_from_collection(self.user, self.cid, self.story.pk)
        collections.add_story_to_collection(self.user, self.cid, self.archive.pk)
        self.assertEqual(Bookmark.objects.count(), 2)

    def test_unavailable_stories_are_rejected(self):
        draft = Story.objects.create(status="Draft", publishedrevisionnum=1)
        unpublished = Story.objects.create(status="Published")
        for pk in (draft.pk, unpublished.pk, 999):
            with self.subTest(pk=pk), self.assertRaises(ValidationError):
                collections.add_story_to_collection(self.user, self.cid, pk)
        self.assertFalse(Bookmark.objects.exists())
        self.assertFalse(CollectionBookmark.objects.exists())

    def test_membership_write_failure_rolls_back_automatic_bookmark(self):
        with patch.object(CollectionBookmark, "save", side_effect=IntegrityError("failed insert")):
            with self.assertRaises(IntegrityError):
                collections.add_story_to_collection(self.user, self.cid, self.story.pk)
        self.assertFalse(Bookmark.objects.exists())
        self.assertFalse(CollectionBookmark.objects.exists())

    def test_membership_and_collection_deletion_leave_bookmarks_intact(self):
        bookmark = Bookmark.objects.create(userid=self.user, storyid=self.story)
        second = collections.create_collection(self.user, "Other")
        for cid in (self.cid, second.pk):
            collections.add_story_to_collection(self.user, cid, self.story.pk)
        collections.remove_story_from_collection(self.user, self.cid, self.story.pk)
        with self.assertRaisesMessage(ValidationError, "not in"):
            collections.remove_story_from_collection(self.user, self.cid, self.story.pk)
        self.assertEqual(CollectionBookmark.objects.get().collectionid, second.pk)
        collections.delete_collection(self.user, second.pk)
        self.assertFalse(CollectionBookmark.objects.exists())
        self.assertEqual(Bookmark.objects.get().datecreated, bookmark.datecreated)

    def test_unbookmark_cascades_only_for_that_user_and_updates_affected_collections(self):
        other = collections.create_collection(self.other, "News")
        extra = collections.create_collection(self.user, "Extra")
        for user, cid in ((self.user, self.cid), (self.user, extra.pk), (self.other, other.pk)):
            collections.add_story_to_collection(user, cid, self.story.pk)
        old = timezone.now() - timedelta(days=1)
        Collection.objects.update(updatedat=old)
        self.assertTrue(unbookmark_story(self.user, self.story.pk))
        self.assertEqual(CollectionBookmark.objects.get().collectionid, other.pk)
        self.assertEqual(Collection.objects.filter(updatedat__gt=old).count(), 2)
        other.refresh_from_db()
        self.assertEqual(other.updatedat, old)

    def test_metadata_and_membership_changes_touch_collection(self):
        for operation, value in (
            (collections.rename_collection, "Today"),
            (collections.add_story_to_collection, self.story.pk),
            (collections.remove_story_from_collection, self.story.pk),
        ):
            old = timezone.now() - timedelta(days=1)
            Collection.objects.filter(pk=self.cid).update(updatedat=old)
            operation(self.user, self.cid, value)
            self.collection.refresh_from_db()
            self.assertGreater(self.collection.updatedat, old)
