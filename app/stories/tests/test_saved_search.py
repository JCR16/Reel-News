from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import connections

from accounts.models import Bookmark
from stories.models import Article, Publisher, RevisionArticle, StoryTag, Tag
from stories.tests.test_story_error_pages import PublicStoryTestCase


class SavedSearchTests(PublicStoryTestCase):
    def setUp(self):
        super().setUp()
        db = self.stories.db
        with connections[db].schema_editor() as editor:
            editor.create_model(Bookmark)
        users = get_user_model().objects.using(db)
        reader = users.create(username="reader")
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
        self.revisions.create(storyid_id=1, revisionnum=2, headline="Confidential", status="Draft")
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
        self.assertContains(response, "2 stories")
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

    def test_main_feed_ignores_query(self):
        response = self.client.get("/?q=unmatched")
        self.assertContains(response, "Ocean research")
        self.assertNotContains(response, 'class="saved-search"')
