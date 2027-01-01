from datetime import datetime, time, timedelta, timezone as datetime_timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth import get_user_model
from django.db import connections
from django.test import override_settings
from django.utils import timezone

from accounts.models import Bookmark
from stories.models import Article, Publisher, RevisionArticle, StoryTag, Tag
from stories.services.saved_search import saved_date_filter_state
from stories.tests.test_story_error_pages import PublicStoryTestCase


class SavedSearchTests(PublicStoryTestCase):
    def setUp(self):
        super().setUp()
        db = self.stories.db
        with connections[db].schema_editor() as editor:
            editor.create_model(Bookmark)
        users = get_user_model().objects.using(db)
        reader = users.create(username="reader")
        self.reader = reader
        other = users.create(username="other")
        self.enterContext(patch("django.contrib.auth.get_user", return_value=reader))
        for pk, status, headline in (
            (1, "Published", "Ocean research"), (2, "Archived", "Arctic research"),
            (3, "Published", "Other research"), (4, "Draft", "Private research"),
            (5, "Published", "Invalid research"),
        ):
            self.stories.create(pk=pk, status=status, publishedrevisionnum=1, currentrevisionnum=2)
            self.revisions.create(storyid_id=pk, revisionnum=1, headline=headline,
                                  summary="Coral reefs" if pk == 1 else "",
                                  status="Rejected" if pk == 5 else "Published")
            Bookmark.objects.using(db).create(userid=other if pk == 3 else reader, storyid_id=pk)
        self.revisions.create(
            storyid_id=1, revisionnum=2, headline="Confidential",
            status="Draft", datecreated=timezone.now(),
        )
        self.revisions.create(
            storyid_id=2, revisionnum=2, headline="Private Arctic draft",
            status="Draft", datecreated=timezone.now(),
        )
        self.topic_ids = []
        for name in ("Environment", "Environmental policy"):
            tag = Tag.objects.using(db).create(name=name, type=Tag.Type.TOPIC)
            StoryTag.objects.using(db).create(storyid_id=1, tagid=tag)
            self.topic_ids.append(tag.tagid)
        technology = Tag.objects.using(db).create(name="Technology", type=Tag.Type.TOPIC)
        StoryTag.objects.using(db).create(storyid_id=2, tagid=technology)
        self.topic_ids.append(technology.tagid)
        biodiversity = Tag.objects.using(db).create(name="Biodiversity")
        testing = Tag.objects.using(db).create(name="Testing")
        StoryTag.objects.using(db).create(storyid_id=1, tagid=biodiversity)
        StoryTag.objects.using(db).create(storyid_id=2, tagid=testing)
        self.tag_ids = [biodiversity.tagid, testing.tagid]
        for number, name in ((1, "Daily Journal"), (2, "Private Press")):
            publisher = Publisher.objects.using(db).create(name=name)
            article = Article.objects.using(db).create(publisherid=publisher)
            RevisionArticle.objects.using(db).create(storyid_id=1, revisionnum=number, articleid=article)

    def search(self, query, **params):
        response = self.client.get("/", {"filter": "saved", "q": query, "sort": "headline", "direction": "asc", **params})
        self.assertEqual(response.status_code, 200)
        return response

    def set_date_test_timestamps(self, now):
        self.stories.filter(storyid=1).update(datecreated=now - timedelta(days=60))
        self.stories.filter(storyid=2).update(datecreated=now - timedelta(days=90))
        self.revisions.filter(storyid_id=1, revisionnum=1).update(
            datecreated=now - timedelta(days=3),
        )
        self.revisions.filter(storyid_id=2, revisionnum=1).update(
            datecreated=now - timedelta(days=40),
        )
        self.revisions.filter(storyid_id=2, revisionnum=2).update(datecreated=now)
        Bookmark.objects.using(self.stories.db).filter(
            userid=self.reader, storyid_id=1,
        ).update(datecreated=now - timedelta(days=3))
        Bookmark.objects.using(self.stories.db).filter(
            userid=self.reader, storyid_id=2,
        ).update(datecreated=now - timedelta(days=40))

    def test_saved_tabs_keep_unfiltered_total_and_use_collections_api(self):
        response = self.search("Ocean", group="topic")
        self.assertContains(response, "1 of 2 stories")
        self.assertContains(response, 'All stories <span class="filters-popup-tab-count">2</span>')
        self.assertContains(response, 'aria-selected="true" aria-controls="stories-panel"')
        self.assertContains(response, 'aria-selected="false" aria-controls="collections-panel"')
        self.assertContains(response, 'data-url="/accounts/collections/" hidden')
        self.assertContains(response, 'aria-label="Search collections"')

    @override_settings(COLLECTION_STORY_LIMIT=12)
    def test_membership_popup_and_saved_card_actions(self):
        response = self.search("")
        self.assertContains(response, 'id="story-collections"', count=1)
        self.assertContains(response, 'data-story-limit="12"')
        self.assertContains(response, 'aria-controls="story-collections"', count=2)
        self.assertContains(response, 'data-collection-story=', count=2)
        self.assertContains(self.search("Ocean"), 'data-collection-story=', count=1)

    @override_settings(COLLECTION_LIMIT=7)
    def test_collection_management_uses_configured_limit_and_csrf_form(self):
        response = self.search("")
        self.assertContains(response, "data-create-collection", count=2)
        self.assertContains(response, 'aria-controls="collection-menu"')
        dialog = response.content.decode().split('<dialog id="collection-dialog"', 1)[1].split("</dialog>", 1)[0]
        self.assertIn('data-limit="7"', dialog)
        self.assertIn('name="csrfmiddlewaretoken"', dialog)
        self.assertIn('name="name" required maxlength="30"', dialog)
        self.assertIn('name="description" maxlength="60"', dialog)
        self.assertIn("will remain bookmarked", dialog)

    def grouped_ids(self, key, query="", **params):
        response = self.search(query, group=key, **params)
        groups = response.context["grouping"]["groups"]
        self.assertContains(response, 'class="saved-section" open', count=len(groups))
        return [(group["name"], [story["id"] for story in group["stories"]]) for group in groups]

    def test_section_identity_survives_renaming_search_sort_and_saved_filters(self):
        topic = self.topic_ids[0]
        identifier = f'data-group-id="topic:{topic}"'
        self.assertContains(self.search("", group="topic"), identifier, count=1)
        Tag.objects.using(self.stories.db).filter(pk=topic).update(name="Climate")
        response = self.search("Ocean", group="topic", direction="desc", topic=topic, filter_set=7)
        self.assertContains(response, identifier, count=1)
        self.assertContains(response, "<strong>Climate</strong>")
        self.assertContains(response, 'name="group" value="topic"')
        self.assertContains(response, 'name="filter_set" value="7"')
        self.assertNotContains(self.search("Arctic", group="topic"), identifier)
        self.assertContains(self.search("", group="topic"), identifier)

    def test_same_named_tags_keep_one_identity_across_filtered_results(self):
        duplicate = Tag.objects.using(self.stories.db).create(name="Biodiversity")
        StoryTag.objects.using(self.stories.db).create(storyid_id=2, tagid=duplicate)
        for query in ("", "Ocean", "Arctic"):
            response = self.search(query, group="tag")
            self.assertContains(response, f'data-group-id="tag:{self.tag_ids[0]}"', count=1)
            self.assertNotContains(response, f'data-group-id="tag:{duplicate.pk}"')

    def test_section_identifiers_are_scoped_to_the_grouping_method(self):
        self.set_date_test_timestamps(datetime(2026, 2, 15, 12, tzinfo=datetime_timezone.utc))
        for method in ("publication_date", "last_updated", "date_saved"):
            self.assertContains(self.search("", group=method), f'data-group-id="{method}:2026-02"')
        self.assertContains(self.search("", group="status"), 'data-group-id="status:Published"')
        StoryTag.objects.using(self.stories.db).filter(storyid_id=1).delete()
        for method in ("tag", "topic"):
            self.assertContains(self.search("", group=method), f'data-group-id="{method}:missing"')

    def test_group_memberships_keep_unique_total_and_sort_within_each_section(self):
        StoryTag.objects.using(self.stories.db).create(storyid_id=2, tagid_id=self.topic_ids[0])
        self.assertEqual(self.grouped_ids("topic"), [
            ("Environment", [2, 1]), ("Environmental policy", [1]), ("Technology", [2]),
        ])
        response = self.search("", group="topic", direction="desc")
        self.assertContains(response, "2 saved stories")
        self.assertContains(response, 'class="saved-stories-card"', count=4)
        self.assertEqual(self.grouped_ids("topic", direction="desc")[0], ("Environment", [1, 2]))
        self.assertEqual(self.grouped_ids("topic", "ocean", topic=self.topic_ids[0]), [
            ("Environment", [1]), ("Environmental policy", [1]),
        ])

    def test_group_tags_and_status_respect_filters_and_missing_values(self):
        assignments = StoryTag.objects.using(self.stories.db)
        assignments.create(storyid_id=1, tagid_id=self.tag_ids[1])
        assignments.filter(storyid_id=2, tagid_id=self.tag_ids[1]).delete()
        self.assertEqual(self.grouped_ids("tag"), [
            ("Biodiversity", [1]), ("Testing", [1]), ("Uncategorized", [2]),
        ])
        self.assertEqual(self.grouped_ids("status"), [("Active", [1]), ("Archived", [2])])
        self.assertEqual(self.grouped_ids("status", story_status="archived"), [("Archived", [2])])
        self.assertEqual(self.grouped_ids("topic", "no such story"), [])
        for key in ("", "invalid"):
            response = self.search("", group=key)
            self.assertNotContains(response, 'class="saved-section"')
            self.assertContains(response, 'class="saved-stories-grid"', count=1)

    def test_month_groups_use_public_dates_and_bookmark_date(self):
        now = datetime(2026, 2, 15, 12, tzinfo=datetime_timezone.utc)
        self.set_date_test_timestamps(now)
        self.revisions.filter(storyid_id=1, revisionnum=1).update(
            datecreated=now - timedelta(days=80),
        )
        self.revisions.filter(storyid_id=1, revisionnum=2).update(status="Published", datecreated=now)
        self.stories.filter(storyid=1).update(publishedrevisionnum=2)
        self.assertEqual(self.grouped_ids("publication_date"), [
            ("January 2026", [2]), ("November 2025", [1]),
        ])
        for key in ("date_saved", "last_updated"):
            self.assertEqual(self.grouped_ids(key), [("February 2026", [1]), ("January 2026", [2])])
        self.revisions.filter(storyid_id=1, revisionnum=2).update(datecreated=None)
        self.assertEqual(self.grouped_ids("last_updated"), [("January 2026", [2]), ("Uncategorized", [1])])

    def test_scopes_only_match_the_selected_field(self):
        terms = {"headline": "cEaN", "summary": "RAL re", "topic": "vIron", "tag": "diVers", "publisher": "LY jou"}
        for scope in terms:
            for field, term in terms.items():
                with self.subTest(scope=scope, field=field):
                    response = self.search(term, scope=scope)
                    ids = [story["id"] for story in response.context["stories"]]
                    self.assertEqual(ids, [1] if scope == field else [])
                    self.assertContains(response, f'name="scope" value="{scope}"')
                    self.assertContains(response, f'&amp;scope={scope}')
        self.assertContains(self.search("reefs", scope="invalid"), 'name="scope" value="all"')
        self.assertContains(self.search("private press", scope="publisher"), "0 of 2 stories")

    def test_multiple_scopes_use_or_and_keep_other_fields_out(self):
        for term in ("coral", "journal"):
            response = self.search(term, scope="publisher,summary")
            self.assertContains(response, "1 of 2 stories")
            self.assertContains(response, "2 fields")
            self.assertContains(response, 'name="scope" value="summary,publisher"')
        self.assertContains(self.search("ocean", scope="topic,tag"), "0 of 2 stories")
        for term in ("environment", "diversity"):
            self.assertContains(self.search(term, scope=["topic", "tag"]), "1 of 2 stories")

    def test_scope_normalization(self):
        for scope in ("", "bad", "all,topic", "headline,summary,publisher,tag,topic"):
            self.assertContains(self.search("ocean", scope=scope), 'name="scope" value="all"')
        response = self.search("ocean", scope="topic,topic,bad")
        self.assertContains(response, 'name="scope" value="topic"')
        self.assertContains(response, "0 of 2 stories")

    def test_partial_matches_across_published_fields_without_duplicates(self):
        for query in ("  cEaN ", "RAL re", "vIron", "LY jou", "diVers"):
            with self.subTest(query=query):
                response = self.search(query)
                self.assertEqual([row["id"] for row in response.context["stories"]], [1])
                self.assertContains(response, "1 of 2 stories")

    def test_saved_scope_archives_sort_and_clear(self):
        for query in ("research", "   "):
            response = self.search(query)
            self.assertEqual([row["id"] for row in response.context["stories"]], [2, 1])
        self.assertContains(response, "2 saved stories")
        self.assertContains(response, 'name="direction" value="asc"')
        self.assertContains(response, 'name="sort" value="headline"')
        self.assertContains(response, 'href="?filter=saved&amp;sort=headline&amp;direction=asc"')
        self.assertContains(self.search("research"), "q=research&amp;sort=updated")

    def test_hidden_content_and_unmatched_queries(self):
        for query in ("confidential", "private press", "other research", "invalid", "<script>"):
            response = self.search(query)
            self.assertContains(response, "No saved stories match")
            self.assertContains(response, "0 of 2 stories")
            self.assertNotContains(response, 'class="saved-stories-card"')

    def test_selected_topics_and_tags_filter_without_duplicate_stories(self):
        response = self.search("", topic=self.topic_ids[:2])
        self.assertEqual([story["id"] for story in response.context["stories"]], [1])
        self.assertTrue(response.context["filters_active"])
        self.assertEqual(response.context["saved_total"], 2)
        self.assertContains(response, "1 of 2 stories")

        response = self.search("", topic=self.topic_ids[:2], tag=self.tag_ids[0])
        self.assertEqual([story["id"] for story in response.context["stories"]], [1])
        self.assertContains(response, "1 of 2 stories")
        rendered = response.content.decode()
        self.assertRegex(rendered, rf'aria-checked="true"\s+data-filter-id="{self.topic_ids[0]}"')
        self.assertIn(
            f'data-active-filter data-filter-category="topics" data-filter-id="{self.topic_ids[0]}"',
            rendered,
        )
        self.assertIn(
            f'data-active-filter data-filter-category="tags" data-filter-id="{self.tag_ids[0]}"',
            rendered,
        )

    def test_active_filter_heading_and_pills_are_separate_from_results(self):
        self.assertNotContains(self.search(""), 'class="saved-filter-heading"')
        response = self.search("", topic=self.topic_ids, tag=self.tag_ids)
        html = response.content.decode()
        heading = html.index('class="saved-filter-heading"')
        pills = html.index('id="saved-filter-pills"')
        self.assertIn('class="saved-active-filter-label">Filters</span>', html[heading:pills])
        self.assertIn("data-clear-active-filters", html[heading:pills])
        self.assertIn('class="saved-filter-overflow"', html[pills:html.index('class="saved-results-bar"')])
        self.assertContains(response, 'aria-controls="saved-filter-pills"', count=1)
        # A set can remain associated after its last individual filter is removed.
        self.assertContains(self.search("", filter_set=7), 'class="saved-filter-set-link"')

    def test_categories_use_or_within_and_and_between(self):
        response = self.search("", topic=self.topic_ids, sort="headline", direction="asc")
        self.assertEqual([story["id"] for story in response.context["stories"]], [2, 1])
        self.assertTrue(response.context["filters_active"])
        self.assertContains(response, "2 of 2 stories")

        response = self.search("", tag=self.tag_ids, sort="headline", direction="asc")
        self.assertEqual([story["id"] for story in response.context["stories"]], [2, 1])
        self.assertContains(response, "2 of 2 stories")

        response = self.search("", topic=self.topic_ids[0], tag=self.tag_ids[1])
        self.assertEqual(response.context["stories"], [])
        self.assertContains(response, "No saved stories match the selected filters.")

    def test_filters_combine_with_search_and_invalid_ids_are_ignored(self):
        response = self.search(
            "ocean", scope="headline", topic=self.topic_ids[0], tag=self.tag_ids[0],
        )
        self.assertEqual([story["id"] for story in response.context["stories"]], [1])
        self.assertContains(response, "1 of 2 stories")

        response = self.search("", topic=["invalid", 999999], tag=999999)
        self.assertEqual([story["id"] for story in response.context["stories"]], [2, 1])
        self.assertFalse(response.context["filters_active"])

    def test_story_status_filters_use_public_lifecycle_and_render_active_state(self):
        all_stories = self.search("")
        self.assertEqual([story["id"] for story in all_stories.context["stories"]], [2, 1])
        self.assertEqual(all_stories.context["story_status_state"]["label"], "All stories")
        self.assertFalse(all_stories.context["filters_active"])

        active = self.search("", story_status="active")
        self.assertEqual([story["id"] for story in active.context["stories"]], [1])
        self.assertEqual(active.context["saved_total"], 2)
        self.assertEqual(active.context["story_status_state"]["label"], "Active")
        self.assertTrue(active.context["filters_active"])
        self.assertContains(active, "Status: Active")
        self.assertContains(active, 'name="story_status" value="active"')

        archived = self.search("", story_status="archived")
        self.assertEqual([story["id"] for story in archived.context["stories"]], [2])
        self.assertEqual(archived.context["story_status_state"]["label"], "Archived")
        self.assertContains(archived, "Status: Archived")
        self.assertContains(archived, "Arctic research")
        self.assertNotContains(archived, "Private Arctic draft")

    def test_story_status_combines_with_search_and_other_filters(self):
        response = self.search(
            "arctic", scope="headline", story_status="archived",
            topic=self.topic_ids[-1], tag=self.tag_ids[-1],
        )
        self.assertEqual([story["id"] for story in response.context["stories"]], [2])
        self.assertContains(response, "1 of 2 stories")

        no_match = self.search(
            "arctic", scope="headline", story_status="archived",
            topic=self.topic_ids[0],
        )
        self.assertEqual(no_match.context["stories"], [])
        self.assertContains(no_match, "No saved stories match")

    def test_invalid_story_status_is_treated_as_all_stories(self):
        response = self.search("", story_status="deleted")
        self.assertEqual([story["id"] for story in response.context["stories"]], [2, 1])
        self.assertEqual(response.context["story_status_state"]["value"], "all")
        self.assertFalse(response.context["filters_active"])

    def test_date_presets_use_original_publication_latest_published_update_and_saved_time(self):
        now = timezone.now()
        self.set_date_test_timestamps(now)

        published = self.search("", publication_date="week")
        self.assertEqual([story["id"] for story in published.context["stories"]], [1])

        updated = self.search("", last_updated="week")
        self.assertEqual([story["id"] for story in updated.context["stories"]], [1])

        saved = self.search("", date_saved="week")
        self.assertEqual([story["id"] for story in saved.context["stories"]], [1])
        self.assertContains(saved, "Saved: Past week")

    def test_rolling_window_includes_its_exact_start_boundary(self):
        now = datetime(2026, 12, 24, 12, tzinfo=datetime_timezone.utc)
        cutoff = now - timedelta(hours=24)
        bookmarks = Bookmark.objects.using(self.stories.db).filter(userid=self.reader)
        bookmarks.update(datecreated=cutoff - timedelta(seconds=1))
        bookmarks.filter(storyid_id=1).update(datecreated=cutoff)
        bookmarks.filter(storyid_id=2).update(datecreated=cutoff - timedelta(microseconds=1))

        with patch("stories.services.saved_search.timezone.now", return_value=now):
            response = self.search("", date_saved="24h")

        self.assertEqual([story["id"] for story in response.context["stories"]], [1])

    def test_calendar_relative_ranges_use_local_timezone_and_leap_dates(self):
        now = datetime(2024, 3, 31, 12, tzinfo=datetime_timezone.utc)
        with timezone.override(ZoneInfo("America/New_York")):
            _, ranges = saved_date_filter_state({
                "publication_date": "month",
                "last_updated": "year",
                "date_saved": "week",
            }, now=now)

            self.assertEqual(
                timezone.localtime(ranges["publication_date"][0]).isoformat(),
                "2024-02-29T08:00:00-05:00",
            )
            self.assertEqual(
                timezone.localtime(ranges["last_updated"][0]).isoformat(),
                "2023-03-31T08:00:00-04:00",
            )
            self.assertEqual(
                timezone.localtime(ranges["date_saved"][0]).isoformat(),
                "2024-03-24T08:00:00-04:00",
            )

    def test_custom_range_includes_the_entire_end_date_in_active_timezone(self):
        from_date = datetime(2026, 11, 1).date()
        to_date = datetime(2026, 11, 2).date()
        with timezone.override(ZoneInfo("America/Los_Angeles")):
            local_tz = timezone.get_current_timezone()
            end_exclusive = timezone.make_aware(
                datetime.combine(to_date + timedelta(days=1), time.min), local_tz,
            )
            self.revisions.filter(storyid_id=1, revisionnum=1).update(
                datecreated=end_exclusive - timedelta(microseconds=1),
            )
            self.revisions.filter(storyid_id=2, revisionnum=1).update(
                datecreated=end_exclusive,
            )
            response = self.search(
                "", publication_date="custom",
                publication_date_from=from_date.isoformat(),
                publication_date_to=to_date.isoformat(),
            )

        self.assertEqual([story["id"] for story in response.context["stories"]], [1])
        self.assertContains(response, "Published: Nov 1, 2026 – Nov 2, 2026")
        self.assertContains(response, 'data-active-date-filter="publication_date"')
        self.assertContains(response, 'name="publication_date" value="custom"')
        self.assertContains(response, 'name="publication_date_from" value="2026-11-01"')

    def test_invalid_custom_ranges_do_not_filter_or_count_as_active(self):
        for date_params in (
            {"publication_date": "custom", "publication_date_from": "2026-12-01"},
            {
                "publication_date": "custom",
                "publication_date_from": "2026-12-02",
                "publication_date_to": "2026-12-01",
            },
        ):
            with self.subTest(date_params=date_params):
                response = self.search("", **date_params)
                self.assertEqual([story["id"] for story in response.context["stories"]], [2, 1])
                self.assertFalse(response.context["filters_active"])
                self.assertContains(response, 'name="publication_date" value="custom"')
                self.assertNotContains(response, 'data-active-date-filter="publication_date"')

    def test_date_categories_combine_with_each_other_search_and_topic_filters(self):
        now = timezone.now()
        self.set_date_test_timestamps(now)
        bookmarks = Bookmark.objects.using(self.stories.db)
        bookmarks.filter(userid=self.reader, storyid_id=1).update(
            datecreated=now - timedelta(days=40),
        )
        bookmarks.filter(userid=self.reader, storyid_id=2).update(
            datecreated=now - timedelta(days=3),
        )

        self.assertEqual(
            [story["id"] for story in self.search("", publication_date="week").context["stories"]],
            [1],
        )
        self.assertEqual(
            [story["id"] for story in self.search("", date_saved="week").context["stories"]],
            [2],
        )
        combined = self.search("", publication_date="week", date_saved="week")
        self.assertEqual(combined.context["stories"], [])

        bookmarks.filter(userid=self.reader, storyid_id=1).update(
            datecreated=now - timedelta(days=3),
        )
        combined = self.search(
            "ocean", scope="headline", topic=self.topic_ids[0],
            publication_date="week", date_saved="week",
        )
        self.assertEqual([story["id"] for story in combined.context["stories"]], [1])
        self.assertEqual(combined.context["selected_date_filters"]["publication_date"]["summary"], "Past week")

    def test_active_date_filters_exclude_missing_publication_and_update_timestamps(self):
        now = timezone.now()
        self.revisions.filter(storyid_id=1, revisionnum=1).update(datecreated=None)
        self.revisions.filter(storyid_id=2, revisionnum=1).update(
            datecreated=now - timedelta(days=2),
        )

        published = self.search("", publication_date="week")
        self.assertEqual([story["id"] for story in published.context["stories"]], [2])
        updated = self.search("", last_updated="week")
        self.assertEqual([story["id"] for story in updated.context["stories"]], [2])
        unrestricted = self.search("", publication_date="any")
        self.assertEqual([story["id"] for story in unrestricted.context["stories"]], [2, 1])

    def test_main_feed_ignores_query(self):
        response = self.client.get("/?q=unmatched")
        self.assertContains(response, "Ocean research")
        self.assertNotContains(response, 'class="saved-search"')

    def test_saved_filter_set_association_is_carried_by_saved_search_controls(self):
        response = self.client.get("/?filter=saved&filter_set=12")
        self.assertContains(response, 'data-saved-filter-sets')
        self.assertContains(response, 'data-api-url="/accounts/filter-sets/"')
        self.assertContains(response, 'name="filter_set" value="12"')
        self.assertContains(response, 'role="tablist" aria-label="Filter views"')
        self.assertContains(response, 'data-filters-panel="filters"')
        self.assertContains(response, 'data-filters-panel="sets"')
        self.assertContains(response, 'data-filter-set-context')
        self.assertContains(response, 'data-context-save')
        self.assertNotContains(response, 'data-filter-section="saved-filter-sets"')
