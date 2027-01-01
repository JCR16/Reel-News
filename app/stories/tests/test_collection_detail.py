from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connections, router
from django.urls import reverse
from django.utils import timezone

from accounts.models import Bookmark, Collection, CollectionBookmark
from accounts.services import collection_manager
from accounts.services.bookmark_manager import unbookmark_story
from stories.tests.test_story_error_pages import PublicStoryTestCase


class CollectionDetailTests(PublicStoryTestCase):
    def setUp(self):
        super().setUp()
        db = self.stories.db
        self.enterContext(patch.object(router, "db_for_write", return_value=db))
        with connections[db].schema_editor() as editor:
            for model in (Bookmark, Collection, CollectionBookmark):
                editor.create_model(model)
        self.reader = get_user_model().objects.create(username="reader")
        self.auth = self.enterContext(patch("django.contrib.auth.get_user", return_value=self.reader))
        self.collection = collection_manager.create_collection(self.reader, "Local news", "Our city")
        self.url = reverse("saved_collection", args=[self.collection.pk])

    def add(self, title, status="Published"):
        story = self.stories.create(status=status, publishedrevisionnum=1, currentrevisionnum=2)
        self.revisions.create(storyid=story, revisionnum=1, headline=title, status="Published")
        self.revisions.create(storyid=story, revisionnum=2, headline="Private draft", status="Draft")
        collection_manager.add_story_to_collection(self.reader, self.collection.pk, story.pk)
        return story

    def test_private_and_deleted_collections(self):
        self.auth.return_value = AnonymousUser()
        self.assertEqual(self.client.get(self.url).status_code, 302)
        self.auth.return_value = get_user_model().objects.create(username="other")
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.auth.return_value = self.reader
        collection_manager.delete_collection(self.reader, self.collection.pk)
        self.assertEqual(self.client.get(self.url).status_code, 404)

    def test_navigation_and_empty_state(self):
        listing = self.client.get(reverse("collections")).json()["collections"]
        self.assertEqual(listing[0]["detail_url"], self.url)
        response = self.client.get(self.url)
        self.assertContains(response, "All collections")
        self.assertContains(response, "filter=saved&amp;tab=collections")
        self.assertContains(response, 'data-saved-return="{}" aria-current="page"'.format(self.reader.pk))
        self.assertContains(response, "No stories in this collection yet")
        self.assertContains(response, "0 stories")
        self.assertContains(response, 'id="filters-toggle"')
        self.assertContains(response, 'id="stories-panel"')
        self.assertContains(response, 'data-date-filter-options="date_added"')
        self.assertContains(response, 'data-group="date_added"')
        self.assertContains(response, f'action="{self.url}"')
        self.assertTemplateUsed(response, "stories/_collection_dialog.html")

    def test_only_members_in_added_order_with_saved_actions(self):
        older = self.add("First")
        newer = self.add("Second", "Archived")
        other = self.stories.create(status="Published", publishedrevisionnum=1)
        self.revisions.create(storyid=other, revisionnum=1, status="Published", headline="Unrelated")
        Bookmark.objects.create(userid=self.reader, storyid=other)
        added = timezone.now() - timedelta(days=8)
        CollectionBookmark.objects.filter(storyid=older.pk).update(addedat=added)
        response = self.client.get(self.url)
        self.assertEqual([s["id"] for s in response.context["stories"]], [newer.pk, older.pk])
        self.assertContains(response, "Our city")
        self.assertContains(response, "2 stories")
        self.assertContains(response, f'Added <time datetime="{added.date()}"')
        self.assertNotContains(response, "Saved <time")
        self.assertNotContains(response, "Private draft")
        self.assertNotContains(response, "Unrelated")
        for action in ("bookmark-button", "story-collections-button", "share-button"):
            self.assertContains(response, f'class="{action}"', count=2)

    def test_membership_removal_and_unbookmark(self):
        first = self.add("First")
        second = self.add("Second")
        collection_manager.remove_story_from_collection(self.reader, self.collection.pk, first.pk)
        response = self.client.get(self.url)
        self.assertContains(response, "1 story")
        self.assertNotContains(response, "First")
        self.assertTrue(Bookmark.objects.filter(userid=self.reader, storyid=first).exists())
        unbookmark_story(self.reader, second.pk)
        self.assertContains(self.client.get(self.url), "No stories in this collection yet")

    def test_story_detail_uses_shared_collection_picker_for_authenticated_user(self):
        story = self.add("First")
        response = self.client.get(reverse("story_detail", args=[story.pk]))
        self.assertContains(response, f'data-collection-story="{story.pk}"')
        self.assertContains(response, 'data-story-collection-actions')
        self.assertContains(response, 'aria-controls="story-collections"')
        self.assertContains(response, 'id="story-collections"', count=1)
        self.assertContains(response, 'id="collection-dialog"', count=1)
        self.assertContains(response, "stories/js/collection-picker.js")
        self.assertContains(response, "stories/js/collection-actions.js")
        self.assertContains(response, 'data-story-limit="')
        self.assertContains(response, 'class="bookmark-button"')

        # A historical revision still targets the original story, not the revision.
        self.revisions.filter(storyid_id=story.pk, revisionnum=2).update(status="Published")
        self.stories.filter(pk=story.pk).update(publishedrevisionnum=2)
        historical = self.client.get(reverse("story_revision", args=[story.pk, 1]))
        self.assertContains(historical, f'data-collection-story="{story.pk}"')
        self.assertContains(historical, 'id="story-collections"', count=1)

    def test_story_detail_does_not_expose_collection_controls_to_guest(self):
        story = self.add("First")
        self.auth.return_value = AnonymousUser()
        response = self.client.get(reverse("story_detail", args=[story.pk]))
        self.assertNotContains(response, 'data-collection-story=')
        self.assertNotContains(response, 'id="story-collections"')
        self.assertNotContains(response, "stories/js/collection-actions.js")
        self.assertContains(response, 'class="share-button"')
