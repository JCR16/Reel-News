from unittest.mock import patch

from django import forms
from django.contrib.admin import AdminSite
from django.db import router
from django.test import SimpleTestCase

from stories.admin import StoryAdmin, TagAdmin
from stories.forms import StoryAdminForm, TagAdminForm
from stories.models import Story, Tag
from stories.tests.test_story_error_pages import PublicStoryTestCase


class TagTypeTests(SimpleTestCase):
    def test_type_choices_and_default(self):
        self.assertEqual(Tag().type, "tag")
        field = TagAdminForm.base_fields["type"]
        self.assertIsInstance(field.widget, forms.Select)
        self.assertEqual(list(field.choices), [("topic", "Topic"), ("tag", "Tag")])
        with self.assertRaises(forms.ValidationError):
            field.clean("invalid")

    def test_type_visible_in_admin_and_story_choices(self):
        admin = TagAdmin(Tag, AdminSite())
        self.assertIn("type", admin.list_display)
        self.assertIn("type", admin.list_filter)
        fields = StoryAdminForm.base_fields
        self.assertEqual(fields["topics"].label_from_instance(Tag(type="topic", name="Sports")), "Sports")
        self.assertEqual(fields["tags"].label_from_instance(Tag(name="Tennis")), "Tennis")


class StoryAssignmentTests(PublicStoryTestCase):
    def test_separate_choices_and_independent_edits(self):
        self.enterContext(patch.object(router, "db_for_write", return_value=self.stories.db))
        story = self.stories.create()
        topic = Tag.objects.create(type=Tag.Type.TOPIC, name="Sports")
        tag = Tag.objects.create(name="Tennis")
        admin = StoryAdmin(Story, AdminSite())
        form = StoryAdminForm(instance=story)
        for name, allowed, other in (("topics", topic, tag), ("tags", tag, topic)):
            field = form.fields[name]
            self.assertEqual(list(field.queryset), [allowed])
            with self.assertRaises(forms.ValidationError):
                field.clean([other.pk])

        with patch("django.contrib.admin.ModelAdmin.save_related"):
            for topics, tags in (([topic], [tag]), ([topic], []), ([], [tag])):
                form.cleaned_data = {"topics": topics, "tags": tags}
                admin.save_related(None, form, [], True)
                reopened = StoryAdminForm(instance=story)
                self.assertEqual(list(reopened.fields["topics"].initial), topics)
                self.assertEqual(list(reopened.fields["tags"].initial), tags)
