from django import forms
from django.contrib.admin import AdminSite
from django.test import SimpleTestCase

from stories.admin import TagAdmin
from stories.forms import StoryAdminForm, TagAdminForm
from stories.models import Tag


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
        choices = StoryAdminForm.base_fields["tags"]
        self.assertEqual(choices.label_from_instance(Tag(type="topic", name="Sports")), "Topic — Sports")
        self.assertEqual(choices.label_from_instance(Tag(name="Tennis")), "Tag — Tennis")
