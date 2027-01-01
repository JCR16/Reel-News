import json
from datetime import timedelta

from django.conf import settings
from django.db import connections
from django.middleware.csrf import get_token
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.test import Client, RequestFactory, override_settings

from accounts.models import Bookmark, Collection, CollectionBookmark
from accounts.services import collection_manager
from accounts.services.bookmark_manager import unbookmark_story
from accounts.tests.test_collection_manager import CollectionTestCase
from stories.models import Story


@override_settings(SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies")
class CollectionEndpointTests(CollectionTestCase):
    root = "/accounts/collections/"

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)
        self.detail = f"{self.root}{self.cid}/"
        self.stories = f"{self.detail}stories/"
        self.member = f"{self.stories}{self.story.pk}/"
        self.writes = [
            ("POST", self.root, {"name": "Science"}),
            ("PATCH", self.detail, {"name": "New name"}),
            ("POST", self.stories, {"storyID": self.story.pk}),
            ("DELETE", self.member, {}),
            ("DELETE", self.detail, {}),
        ]

    def test_collection_lifecycle_and_counts(self):
        collection_manager.create_collection(self.other, "Private")
        response = self.client.post(
            self.root, {"name": " Science ", "description": " Read later "},
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        created = response.json()["collection"]
        self.assertEqual(created["name"], "Science")
        self.assertEqual(created["description"], "Read later")
        self.assertEqual(created["story_count"], 0)
        self.assertIn("created_at", created)
        self.assertIn("updated_at", created)
        detail = f"{self.root}{created['id']}/"
        self.assertEqual(self.client.get(detail).json(), {"collection": created})
        response = self.client.patch(detail, {"name": "Research"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["collection"]["description"], "Read later")
        response = self.client.patch(detail, {"description": None}, content_type="application/json")
        self.assertIsNone(response.json()["collection"]["description"])
        items = self.client.get(self.root, {"userID": self.other.pk}).json()
        self.assertEqual(items["count"], 2)
        self.assertCountEqual([item["name"] for item in items["collections"]], ["News", "Research"])
        self.assertEqual(self.client.delete(detail).status_code, 204)
        self.assertEqual(self.client.get(detail).status_code, 404)

    def test_previews_rank_recent_usable_images_and_backfill_after_removal(self):
        now = timezone.now()
        order = [4, 1, 6, 3, 0, 5, 2]
        stories = {}
        for index in order:
            image = {0: None, 1: "  ", 2: "https://localhost/private"}.get(
                index, f"https://cdn.example.org/{index}.jpg",
            )
            story = Story.objects.create(status="Published", publishedrevisionnum=1, imageurl=image)
            stories[index] = story
            member = collection_manager.add_story_to_collection(self.user, self.cid, story.pk)
            CollectionBookmark.objects.filter(pk=member.pk).update(addedat=now - timedelta(days=index))

        def check(count, indices):
            item = self.client.get(self.root).json()["collections"][0]
            self.assertEqual(item["story_count"], count)
            self.assertEqual(item["preview_images"], [stories[i].imageurl for i in indices])

        check(7, [3, 4, 5])
        self.client.delete(f"{self.stories}{stories[4].pk}/")
        check(6, [3, 5, 6])
        unbookmark_story(self.user, stories[3].pk)
        check(5, [5, 6])
        self.client.post(self.stories, {"storyID": stories[4].pk}, content_type="application/json")
        check(6, [4, 5, 6])

    def test_previews_are_owner_scoped_and_skip_unpublished_stories(self):
        private = collection_manager.create_collection(self.other, "Private")
        self.story.imageurl = "https://cdn.example.org/private.jpg"
        self.story.save()
        collection_manager.add_story_to_collection(self.other, private.pk, self.story.pk)
        collection_manager.add_story_to_collection(self.user, self.cid, self.archive.pk)
        self.assertEqual(self.client.get(self.root).json()["collections"][0]["preview_images"], [])
        self.archive.imageurl = "https://images.unsplash.com/photo-1?fit=crop&w=2000"
        self.archive.save()
        data = self.client.get(self.root, {"include": "memberships"}).json()
        self.assertEqual(data["collections"][0]["preview_images"],
                         ["https://images.unsplash.com/photo-1?fit=crop&w=480"])
        self.archive.publishedrevisionnum = None
        self.archive.save()
        item = self.client.get(self.root).json()["collections"][0]
        self.assertEqual(item["preview_images"], [])
        self.assertEqual(item["story_count"], 1)

    def test_preview_queries_do_not_scale_with_collection_count(self):
        self.story.imageurl = "https://cdn.example.org/story.jpg?size=large"
        self.story.save()
        collections = [self.collection] + [
            collection_manager.create_collection(self.user, f"Group {i}") for i in range(49)
        ]
        for collection in collections:
            collection_manager.add_story_to_collection(self.user, collection.pk, self.story.pk)
        with CaptureQueriesContext(connections[self.user._state.db]) as queries:
            previews = collection_manager.get_collection_previews(self.user)
        self.assertEqual(len(queries), 1)
        self.assertEqual(previews, {item.pk: [self.story.imageurl] for item in collections})

    def test_membership_summary_is_opt_in_and_owner_scoped(self):
        empty = collection_manager.create_collection(self.user, "Empty")
        private = collection_manager.create_collection(self.other, "Private")
        collection_manager.add_story_to_collection(self.user, self.cid, self.story.pk)
        collection_manager.add_story_to_collection(self.other, private.pk, self.archive.pk)
        self.assertNotIn("story_ids", self.client.get(self.root).json()["collections"][0])
        query = {"include": "memberships", "userID": self.other.pk}
        items = self.client.get(self.root, query).json()["collections"]
        self.assertEqual({item["id"]: item["story_ids"] for item in items},
                         {self.cid: [self.story.pk], empty.pk: []})
        self.assertTrue(all(item["story_count"] == len(item["story_ids"]) for item in items))
        self.client.delete(self.member)
        items = self.client.get(self.root, query).json()["collections"]
        self.assertTrue(all(not item["story_ids"] for item in items))
        self.assertTrue(Bookmark.objects.filter(userid=self.user, storyid=self.story).exists())

    def test_memberships_bookmark_automatically_and_never_unsave_on_removal(self):
        for field, story in (("storyID", self.story), ("story_id", self.archive)):
            response = self.client.post(self.stories, {field: story.pk}, content_type="application/json")
            self.assertEqual(response.status_code, 201)
            self.assertEqual(response.json()["membership"]["story_id"], story.pk)
            self.assertTrue(Bookmark.objects.filter(userid=self.user, storyid=story).exists())
        self.assertEqual(self.client.get(self.root).json()["collections"][0]["story_count"], 2)
        self.assertEqual(self.client.get(self.detail).json()["collection"]["story_count"], 2)
        items = self.client.get(self.stories).json()
        self.assertEqual(items["count"], 2)
        self.assertCountEqual([item["story_id"] for item in items["stories"]], [self.story.pk, self.archive.pk])
        self.assertTrue(all(item["added_at"] for item in items["stories"]))
        self.assertEqual(self.client.delete(self.member).status_code, 204)
        self.assertEqual(self.client.delete(self.member).status_code, 404)
        self.assertEqual(self.client.get(self.detail).json()["collection"]["story_count"], 1)
        self.assertEqual(self.client.delete(self.detail).status_code, 204)
        self.assertFalse(CollectionBookmark.objects.exists())
        self.assertEqual(Bookmark.objects.filter(userid=self.user).count(), 2)

    def test_authentication_required_for_every_operation(self):
        guest = Client()
        reads = [("GET", path, {}) for path in (self.root, self.detail, self.stories)]
        for method, path, payload in reads + self.writes:
            with self.subTest(method=method, path=path):
                response = guest.generic(method, path, json.dumps(payload), "application/json")
                self.assertEqual(response.status_code, 401)
                self.assertIn("error", response.json())

    def test_foreign_and_nonexistent_collections_return_identical_errors(self):
        collection_manager.add_story_to_collection(self.user, self.cid, self.story.pk)
        self.client.force_login(self.other)
        reads = [("GET", self.detail, {}), ("GET", self.stories, {})]
        for method, path, payload in reads + self.writes[1:]:
            with self.subTest(method=method, path=path):
                for url in (path, path.replace(self.detail, self.root + "999/")):
                    response = self.client.generic(method, url, json.dumps(payload), "application/json")
                    self.assertEqual(response.status_code, 404)
                    self.assertEqual(response.json(), {"error": "Collection not found."})
        self.assertEqual(Collection.objects.get().name, "News")
        self.assertEqual(CollectionBookmark.objects.get().userid, self.user.pk)
        self.assertFalse(Bookmark.objects.filter(userid=self.other).exists())

    def test_body_validation_and_owner_spoofing(self):
        for method, path, payload in self.writes[:3]:
            for body in (b"", b"{", b"[]", b"null", b"\xff", b"{}", json.dumps({**payload, "userID": self.other.pk})):
                with self.subTest(method=method, path=path, body=body):
                    response = self.client.generic(method, path, body, "application/json")
                    self.assertEqual(response.status_code, 400)
                    self.assertIn("error", response.json())
        for payload in ({"name": " "}, {"name": "x" * 31}, {"description": "x" * 61}, {"description": 5}):
            self.assertEqual(self.client.patch(self.detail, payload, content_type="application/json").status_code, 400)
        for payload in ({"storyID": True}, {"storyID": -1}, {"storyID": "1"}, {"storyID": 1, "story_id": 2}):
            self.assertEqual(self.client.post(self.stories, payload, content_type="application/json").status_code, 400)
        self.assertEqual(Collection.objects.get().name, "News")
        self.assertFalse(Bookmark.objects.exists())

    def test_missing_and_inaccessible_stories(self):
        draft = Story.objects.create(status="Draft")
        for pk, expected in ((999, 404), (draft.pk, 400)):
            response = self.client.post(self.stories, {"storyID": pk}, content_type="application/json")
            self.assertEqual(response.status_code, expected)
            self.assertIn("story_id", response.json()["errors"])
        self.assertFalse(Bookmark.objects.exists())

    @override_settings(COLLECTION_LIMIT=2, COLLECTION_STORY_LIMIT=1)
    def test_conflicts_are_reported_without_side_effects(self):
        collection_manager.create_collection(self.user, "Other")
        collection_manager.add_story_to_collection(self.user, self.cid, self.story.pk)
        for method, path, payload, field in (
            ("POST", self.root, {"name": " news "}, "name"),
            ("PATCH", self.detail, {"name": "OTHER"}, "name"),
            ("POST", self.root, {"name": "More"}, "limit"),
            ("POST", self.stories, {"storyID": self.story.pk}, "story_id"),
            ("POST", self.stories, {"storyID": self.archive.pk}, "limit"),
        ):
            with self.subTest(path=path, payload=payload):
                response = self.client.generic(method, path, json.dumps(payload), "application/json")
                self.assertEqual(response.status_code, 409)
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(Bookmark.objects.count(), 1)
        self.assertEqual(CollectionBookmark.objects.count(), 1)

    def test_method_restrictions(self):
        for path, allowed in (
            (self.root, "GET, POST"), (self.detail, "GET, PATCH, DELETE"),
            (self.stories, "GET, POST"), (self.member, "DELETE"),
        ):
            for method in {"GET", "POST", "PATCH", "PUT", "DELETE"} - set(allowed.split(", ")):
                with self.subTest(path=path, method=method):
                    response = self.client.generic(method, path)
                    self.assertEqual(response.status_code, 405)
                    self.assertEqual(response["Allow"], allowed)

    def test_csrf_required_for_every_write(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        request = RequestFactory().get("/")
        token = get_token(request)
        client.cookies[settings.CSRF_COOKIE_NAME] = request.META["CSRF_COOKIE"]
        for method, path, payload in self.writes:
            with self.subTest(method=method, path=path):
                args = (method, path, json.dumps(payload), "application/json")
                self.assertEqual(client.generic(*args).status_code, 403)
                response = client.generic(*args, HTTP_X_CSRFTOKEN=token)
                self.assertIn(response.status_code, (200, 201, 204))
