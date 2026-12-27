import json
from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connections, router
from django.db.utils import ConnectionHandler
from django.test import RequestFactory, SimpleTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import SavedFilterSet
from accounts.views import saved_filter_set_detail, saved_filter_sets
from stories.models import Tag


class SavedFilterSetApiTests(SimpleTestCase):
    def setUp(self):
        self.alias = "saved_filter_set_tests"
        database = ConnectionHandler({
            "default": {},
            self.alias: {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": ":memory:",
            },
        })[self.alias]
        connections[self.alias] = database
        self.addCleanup(connections.__delitem__, self.alias)
        self.addCleanup(database.close)
        with database.schema_editor() as editor:
            for model in (get_user_model(), Tag, SavedFilterSet):
                editor.create_model(model)
        self.enterContext(patch.object(router, "db_for_read", return_value=self.alias))
        self.enterContext(patch.object(router, "db_for_write", return_value=self.alias))

        user_model = get_user_model()
        self.user = user_model.objects.db_manager(self.alias).create_user(username="reader")
        self.other_user = user_model.objects.db_manager(self.alias).create_user(username="other")
        self.topic = Tag.objects.using(self.alias).create(
            name="Environment",
            type=Tag.Type.TOPIC,
        )
        self.tag = Tag.objects.using(self.alias).create(
            name="Research",
            type=Tag.Type.TAG,
        )
        self.factory = RequestFactory()

    @staticmethod
    def configuration(filters=None):
        return {"version": 1, "filters": filters or {}}

    def collection_request(self, method, payload=None, user=None):
        body = "" if payload is None else json.dumps(payload)
        request = self.factory.generic(
            method,
            reverse("saved_filter_sets"),
            data=body,
            content_type="application/json",
        )
        request.user = user or self.user
        return saved_filter_sets(request)

    def detail_request(self, method, filter_set_id, payload=None, user=None):
        body = "" if payload is None else json.dumps(payload)
        request = self.factory.generic(
            method,
            reverse("saved_filter_set_detail", args=[filter_set_id]),
            data=body,
            content_type="application/json",
        )
        request.user = user or self.user
        return saved_filter_set_detail(request, filter_set_id)

    def create_payload(self, **overrides):
        payload = {
            "name": "  Weekly review  ",
            "description": "A useful collection of filters.",
            "configuration": self.configuration({
                "topics": [self.topic.tagid],
                "tags": [self.tag.tagid],
                "publication_date": {"period": "week"},
                "last_updated": {"period": "custom", "from": "2026-01-02", "to": "2026-01-09"},
                "date_saved": {"period": "24h"},
                "story_status": "archived",
            }),
        }
        payload.update(overrides)
        return payload

    def test_create_list_update_rename_and_delete(self):
        created = self.collection_request("POST", self.create_payload())
        self.assertEqual(created.status_code, 201)
        data = json.loads(created.content)["filter_set"]
        self.assertEqual(data["name"], "Weekly review")
        self.assertEqual(data["configuration"], {
            "version": 1,
            "filters": {
                "topics": [self.topic.tagid],
                "tags": [self.tag.tagid],
                "publication_date": {"period": "week"},
                "last_updated": {
                    "period": "custom",
                    "from": "2026-01-02",
                    "to": "2026-01-09",
                },
                "date_saved": {"period": "24h"},
                "story_status": "archived",
            },
        })

        listed = self.collection_request("GET")
        listed_data = json.loads(listed.content)
        self.assertEqual(listed_data["count"], 1)
        self.assertEqual(len(listed_data["filter_sets"]), 1)

        updated_at = timezone.now() + timedelta(days=1)
        with patch("django.db.models.fields.timezone.now", return_value=updated_at):
            updated = self.detail_request(
                "PATCH",
                data["id"],
                {"name": "Renamed", "description": None},
            )
        self.assertEqual(updated.status_code, 200)
        updated_data = json.loads(updated.content)["filter_set"]
        self.assertEqual(updated_data["name"], "Renamed")
        self.assertIsNone(updated_data["description"])
        self.assertEqual(updated_data["updated_at"], updated_at.isoformat())

        deleted = self.detail_request("DELETE", data["id"])
        self.assertEqual(deleted.status_code, 204)
        self.assertEqual(self.collection_request("GET").status_code, 200)
        self.assertEqual(
            json.loads(self.collection_request("GET").content)["count"],
            0,
        )

    def test_users_can_only_list_and_modify_their_own_sets(self):
        created = self.collection_request("POST", self.create_payload())
        filter_set_id = json.loads(created.content)["filter_set"]["id"]

        hidden = self.detail_request(
            "PATCH",
            filter_set_id,
            {"name": "Takeover"},
            user=self.other_user,
        )
        self.assertEqual(hidden.status_code, 404)
        self.assertEqual(
            json.loads(self.collection_request("GET", user=self.other_user).content)["count"],
            0,
        )
        self.assertEqual(
            self.detail_request("DELETE", filter_set_id, user=self.other_user).status_code,
            404,
        )
        self.assertEqual(
            json.loads(self.collection_request("GET").content)["filter_sets"][0]["name"],
            "Weekly review",
        )

    def test_duplicate_names_are_case_and_space_insensitive(self):
        self.assertEqual(
            self.collection_request("POST", self.create_payload()).status_code,
            201,
        )
        duplicate = self.collection_request(
            "POST",
            self.create_payload(name="weekly REVIEW"),
        )
        self.assertEqual(duplicate.status_code, 409)
        self.assertIn("name", json.loads(duplicate.content)["errors"])

    def test_invalid_name_description_and_filter_values_return_field_errors(self):
        cases = (
            (self.create_payload(name="   "), "name"),
            (self.create_payload(name="x" * 81), "name"),
            (self.create_payload(description="x" * 256), "description"),
            (
                self.create_payload(configuration=self.configuration({
                    "topics": [self.tag.tagid],
                })),
                "configuration.filters.topics",
            ),
            (
                self.create_payload(configuration=self.configuration({
                    "publication_date": {
                        "period": "custom",
                        "from": "2026-02-31",
                        "to": "2026-03-01",
                    },
                })),
                "configuration.filters.publication_date",
            ),
            (
                self.create_payload(configuration=self.configuration({
                    "story_status": "deleted",
                })),
                "configuration.filters.story_status",
            ),
            (
                self.create_payload(configuration=self.configuration({
                    "search": "should not be stored",
                })),
                "configuration.filters",
            ),
        )
        for payload, field in cases:
            with self.subTest(field=field):
                response = self.collection_request("POST", payload)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, json.loads(response.content)["errors"])

    def test_empty_sets_are_rejected_on_create_and_configuration_update(self):
        empty_configuration = self.configuration()
        created_empty = self.collection_request(
            "POST",
            self.create_payload(configuration=empty_configuration),
        )
        self.assertEqual(created_empty.status_code, 400)
        self.assertIn(
            "configuration.filters",
            json.loads(created_empty.content)["errors"],
        )

        created = self.collection_request("POST", self.create_payload())
        filter_set_id = json.loads(created.content)["filter_set"]["id"]
        updated_empty = self.detail_request(
            "PATCH",
            filter_set_id,
            {"configuration": empty_configuration},
        )
        self.assertEqual(updated_empty.status_code, 400)
        self.assertIn(
            "configuration.filters",
            json.loads(updated_empty.content)["errors"],
        )

        unchanged = json.loads(self.collection_request("GET").content)["filter_sets"][0]
        self.assertEqual(unchanged["configuration"], json.loads(created.content)["filter_set"]["configuration"])

    def test_existing_empty_sets_can_be_listed_renamed_and_deleted(self):
        legacy = SavedFilterSet.objects.using(self.alias).create(
            userid=self.user,
            name="Legacy empty set",
            description=None,
            configuration=self.configuration(),
        )
        listed = self.collection_request("GET")
        self.assertEqual(json.loads(listed.content)["filter_sets"][0]["id"], legacy.pk)

        renamed = self.detail_request(
            "PATCH",
            legacy.pk,
            {"name": "Still accessible"},
        )
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(json.loads(renamed.content)["filter_set"]["name"], "Still accessible")
        self.assertEqual(self.detail_request("DELETE", legacy.pk).status_code, 204)

    def test_configuration_size_is_limited_to_eight_kilobytes(self):
        extra_topics = [
            Tag(name=f"Topic {index}", type=Tag.Type.TOPIC)
            for index in range(2200)
        ]
        Tag.objects.using(self.alias).bulk_create(extra_topics, batch_size=200)
        topic_ids = list(
            Tag.objects.using(self.alias)
            .filter(type=Tag.Type.TOPIC)
            .values_list("tagid", flat=True)
        )
        response = self.collection_request(
            "POST",
            self.create_payload(configuration=self.configuration({"topics": topic_ids})),
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("8 KB", json.loads(response.content)["errors"]["configuration"][0])

    @override_settings(SAVED_FILTER_SET_LIMIT=1)
    def test_creation_limit_is_per_user_and_returns_conflict(self):
        first = self.collection_request("POST", self.create_payload(name="First"))
        self.assertEqual(first.status_code, 201)
        limit_error = self.collection_request("POST", self.create_payload(name="Second"))
        self.assertEqual(limit_error.status_code, 409)
        self.assertIn("limit", json.loads(limit_error.content)["errors"])

        other_user_set = self.collection_request(
            "POST",
            self.create_payload(name="First"),
            user=self.other_user,
        )
        self.assertEqual(other_user_set.status_code, 201)

    def test_filter_set_endpoints_require_authentication(self):
        request = self.factory.get(reverse("saved_filter_sets"))
        request.user = AnonymousUser()
        response = saved_filter_sets(request)
        self.assertEqual(response.status_code, 302)
