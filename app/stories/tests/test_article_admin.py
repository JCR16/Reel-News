import json
from unittest.mock import patch

from django import forms
from django.contrib.admin import AdminSite
from django.contrib.admin.utils import flatten_fieldsets
from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase, override_settings

from stories.admin import ArticleAdmin, StoryAdmin
from stories.forms import ArticleAdminForm, ArticleFormSet, ArticleInputForm, StoryAdminForm
from stories.models import Article, Publisher, Story


class SourcePaywallInputTests(SimpleTestCase):
    @override_settings(STORAGES={"staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}})
    def test_generation_rows_share_the_classification_panel(self):
        with patch.object(Publisher.objects, "order_by", return_value=Publisher.objects.none()):
            for page in ("generate_story", "generate_revision"):
                html = render_to_string(f"admin/stories/{page}.html", {
                    "formset": ArticleFormSet(), "csrf_token": "test",
                })
                self.assertIn("stories/css/article-input.css", html)
                for index in ("0", "__prefix__"):
                    row = html.split(f'name="form-{index}-title"', 1)[1].split("</fieldset>", 1)[0]
                    fields, panel = row.split('class="article-classification" hidden')
                    self.assertIn(f'name="form-{index}-ispaywalled"', fields)
                    self.assertIn('type="button" class="button revert-paywall"', fields)
                    self.assertIn("Saved paywall status:", fields)
                    self.assertNotIn("Unknown keeps", fields)
                    self.assertIn(f'name="form-{index}-paywall_edited"', html)
                    self.assertIn('role="status"', panel)
                    self.assertIn(f'name="form-{index}-reclassify"', panel)
                    self.assertIn(f'name="form-{index}-bias_feedback"', panel)

    def test_bound_paywall_choice_follows_text_and_survives_invalid_submission(self):
        for choice in ("true", "false", "unknown"):
            form = ArticleInputForm({"text": "Source", "ispaywalled": choice, "paywall_edited": "1"})
            self.assertFalse(form.is_valid())
            fields = list(form.fields)
            start = fields.index("text")
            self.assertEqual(fields[start:start + 3], ["text", "ispaywalled", "reclassify"])
            self.assertIn(f'value="{choice}" selected', str(form["ispaywalled"]))
            self.assertTrue(form.cleaned_data["paywall_edited"])
            self.assertIn('value="1"', str(form["paywall_edited"]))

    def test_story_and_revision_generation_receive_nullable_status_per_source(self):
        admin = StoryAdmin(Story, AdminSite())
        data = {"form-TOTAL_FORMS": "4", "form-INITIAL_FORMS": "0", "form-3-ispaywalled": "unknown"}
        data["form-0-paywall_edited"] = "1"
        data["form-2-paywall_edited"] = "1"
        for index, choice in enumerate(("true", "false", "unknown")):
            data.update({
                f"form-{index}-title": "Example",
                f"form-{index}-link": f"https://example.com/{index}",
                f"form-{index}-publisher": "1",
                f"form-{index}-text": f"Source {index}",
                f"form-{index}-ispaywalled": choice,
            })
        request = RequestFactory().post("/", data)
        request.user = get_user_model()(pk=9, is_superuser=True, is_active=True)
        with (
            patch("django.forms.ModelChoiceField.to_python", return_value=Publisher(pk=1)),
            patch.object(admin, "get_object", return_value=Story(pk=7)),
            patch("stories.admin.messages.success"),
            patch("stories.admin.generate_and_save_story") as generate,
            patch("stories.admin.generate_and_save_revision") as revise,
        ):
            generate.return_value = Story(pk=7)
            self.assertEqual(admin.generate_story_view(request).status_code, 302)
            self.assertEqual(admin.generate_revision_view(request, 7).status_code, 302)
        for sources in (generate.call_args.args[0], revise.call_args.args[1]):
            self.assertEqual([source["ispaywalled"] for source in sources], [True, False, None])
            self.assertEqual([source["paywall_auto"] for source in sources], [False, True, False])


class ArticleAdminClassificationTests(SimpleTestCase):
    def setUp(self):
        self.admin = ArticleAdmin(Article, AdminSite())
        self.request = RequestFactory().post("/")
        self.request.user = get_user_model()(pk=9, is_superuser=True)
        self.article = Article(
            pk=1, added_by_user_id=2, classified_by_user_id=3,
            biascategory="Left", ispolitical=True, biassource="previous-model",
            aibiasscore=0.35, biasconfidence=0.8, biasjustification="Original assessment",
        )

    def submit(self, instance=None, **changes):
        form_class = self.admin.get_form(self.request, instance, change=instance is not None)
        data = {"title": "Edited title"}
        if instance:
            data.update(
                biascategory=instance.biascategory,
                ispolitical=instance.ispolitical,
                biasjustification=instance.biasjustification,
            )
        data.update(changes)
        form = form_class(data=data, instance=instance)
        self.assertTrue(form.is_valid(), form.errors)
        article = form.save(commit=False)
        with patch.object(article, "save") as save:
            self.admin.save_model(self.request, article, form, change=instance is not None)
            save.assert_called_once_with()
        return article

    def test_select_and_category_validation(self):
        political = {"Left", "Lean left", "Center", "Lean right", "Right", "Unclear"}
        nonpolitical = {"Positive bias", "Neutral", "Negative bias", "Unclear"}
        field = ArticleAdminForm().fields["biascategory"]
        self.assertIsInstance(field.widget, forms.Select)
        self.assertEqual(set(dict(field.choices)), political | nonpolitical | {""})
        for setting, allowed in [("true", political), ("false", nonpolitical), ("unknown", set())]:
            for label in political | nonpolitical | {"Unsupported"}:
                with self.subTest(setting=setting, label=label):
                    form = ArticleAdminForm({"biascategory": label, "ispolitical": setting})
                    self.assertEqual(form.is_valid(), label in allowed, form.errors)

    def test_legacy_and_mismatched_categories_survive_unrelated_edits(self):
        for label in ("Legacy", "Neutral"):
            with self.subTest(label=label):
                self.article.biascategory = label
                article = self.submit(self.article)
                self.assertEqual(article.biascategory, label)
                self.assertEqual(article.biassource, "previous-model")
                self.assertEqual(article.classified_by_user_id, 3)
        form = ArticleAdminForm(
            {"biascategory": "Legacy", "ispolitical": "false"},
            instance=Article(biascategory="Legacy", ispolitical=True),
        )
        self.assertIn("biascategory", form.errors)

    def test_publisher_label_and_order_on_add_and_edit(self):
        for obj in (None, self.article):
            fields = flatten_fieldsets(self.admin.get_fieldsets(self.request, obj))
            self.assertEqual(fields[:3], ["title", "publisherid", "link"])
            form = self.admin.get_form(self.request, obj)
            self.assertEqual(form.base_fields["publisherid"].label, "Publisher")

    def test_paywall_follows_single_line_link_on_add_and_edit(self):
        for obj in (None, self.article):
            fields = flatten_fieldsets(self.admin.get_fieldsets(self.request, obj))
            self.assertEqual(fields[fields.index("link") + 1], "ispaywalled")
            form = self.admin.get_form(self.request, obj)
            self.assertIsInstance(form.base_fields["link"].widget, forms.URLInput)
            self.assertEqual(form.base_fields["link"].label, "Article URL")
            self.assertEqual(StoryAdminForm.base_fields["imageurl"].label, "Image URL")

    def test_paywall_choices_and_classification_survive_edits(self):
        source_field = ArticleInputForm().fields["ispaywalled"]
        self.assertIsNone(source_field.clean(None))
        for value, label, expected in (("true", "Yes", True), ("false", "No", False),
                                       ("unknown", "Unknown", None)):
            with self.subTest(value=value):
                self.assertIs(source_field.clean(value), expected)
                article = self.submit(self.article, ispaywalled=value)
                self.assertIs(article.ispaywalled, expected)
                form = self.admin.get_form(self.request, article)(instance=article)
                self.assertEqual(form.fields["ispaywalled"].label, "Paywalled")
                self.assertInHTML(f'<option value="{value}" selected>{label}</option>',
                                  str(form["ispaywalled"]))
                self.assertEqual(article.added_by_user_id, 2)
                self.assertEqual(article.classified_by_user_id, 3)
                self.assertEqual(article.biassource, "previous-model")
                self.assertEqual(article.biascategory, "Left")
                self.assertIs(article.ispolitical, True)
                self.assertEqual(article.aibiasscore, 0.35)
                self.assertEqual(article.biasconfidence, 0.8)
                self.assertEqual(article.biasjustification, "Original assessment")

    def test_article_url_preview_precedes_input_only_for_valid_links(self):
        self.article.link = "https://example.com/news?a=1&b=2"
        form = self.admin.get_form(self.request, self.article)
        html = str(form(instance=self.article)["link"])
        self.assertIn('<p class="url">Currently: <a href=', html)
        self.assertIn('</a><br>Change: <input', html)
        self.assertIn('class="vURLField"', html)
        self.assertIn('href="https://example.com/news?a=1&amp;b=2"', html)
        for link in ("", "javascript:alert(1)"):
            self.article.link = link
            self.assertNotIn("<a ", str(ArticleAdminForm(instance=self.article)["link"]))

    def test_article_fieldsets_on_add_and_edit(self):
        for obj in (None, self.article):
            sections = dict(self.admin.get_fieldsets(self.request, obj))
            self.assertEqual(list(sections), [
                "Article Information", "Classification", "Classification Metadata",
            ])
            self.assertEqual(sections["Article Information"]["fields"], (
                "title", "publisherid", "link", "ispaywalled", "hash", "dateaccessed",
                "datepublished", "lastchecked", "added_by_user",
            ))
            self.assertEqual(sections["Classification"]["fields"], (
                "ispolitical", "biascategory", "biasjustification",
            ))
            metadata = sections["Classification Metadata"]
            self.assertEqual(metadata["fields"], (
                "bias_source", "bias_confidence", "ai_bias_score", "classified_by_user",
            ))
            self.assertIn("collapse", metadata["classes"])
            form = self.admin.get_form(self.request, obj)
            for name in ("dateaccessed", "datepublished", "lastchecked"):
                self.assertFalse(form.base_fields[name].disabled)
            self.assertNotIn("aibiasscore", form.base_fields)
            self.assertEqual(self.admin.ai_bias_score.short_description, "AI bias score")
            self.assertEqual(self.admin.ai_bias_score(self.article), 0.35)
            self.assertEqual(form.base_fields["ispolitical"].label, "Is political")
            self.assertEqual(form.base_fields["biasjustification"].label, "Bias justification")
            self.assertEqual(self.admin.bias_source(self.article), "previous-model")
            self.assertEqual(self.admin.bias_confidence(self.article), 0.8)

    def test_date_disclosure_assets_and_editable_rows(self):
        for path in ("stories/js/article-dates.js", "stories/css/article-admin.css"):
            self.assertIsNotNone(finders.find(path))
        self.assertIn("stories/js/article-dates.js", self.admin.Media.js)
        self.assertIn("stories/css/article-admin.css", self.admin.Media.css["all"])
        for obj in (None, self.article):
            info = self.admin.get_fieldsets(self.request, obj)[0][1]["fields"]
            start = info.index("hash") + 1
            dates = info[start:start + 3]
            self.assertEqual(dates, ("dateaccessed", "datepublished", "lastchecked"))
            fields = self.admin.get_form(self.request, obj).base_fields
            for name in dates:
                self.assertFalse(fields[name].disabled)

    def test_dropdown_uses_context_labels_without_exposing_legacy_as_new_choice(self):
        self.article.biascategory = "Historical"
        form = ArticleAdminForm(instance=self.article)
        script = "stories/js/article-classification.js"
        self.assertIn(script, form.Media.js)
        self.assertIsNotNone(finders.find(script))
        field = form.fields["biascategory"]
        self.assertEqual(json.loads(field.widget.attrs["data-categories"]), {
            "true": ["Left", "Lean left", "Center", "Lean right", "Right", "Unclear"],
            "false": ["Positive bias", "Neutral", "Negative bias", "Unclear"],
        })
        self.assertInHTML('<option value="Historical" selected>Historical</option>', str(form["biascategory"]))
        self.assertNotIn("Historical", dict(ArticleAdminForm().fields["biascategory"].choices))

    def test_help_and_confirmation_baseline_use_saved_not_submitted_values(self):
        form = ArticleAdminForm(
            {"biascategory": "Neutral", "ispolitical": "false"}, instance=self.article
        )
        self.assertTrue(form.is_valid(), form.errors)
        field = form.fields["biascategory"]
        self.assertEqual(field.widget.attrs["data-saved-category"], "Left")
        self.assertEqual(field.widget.attrs["data-saved-political"], "true")
        self.assertIn("Left (Is political: Yes)", field.help_text)
        self.assertIn("AI bias score and confidence", field.help_text)
        self.assertEqual(form["biascategory"].value(), "Neutral")
        new = ArticleAdminForm().fields["biascategory"]
        self.assertNotIn("data-saved-category", new.widget.attrs)
        self.assertNotIn("data-saved-justification", new.widget.attrs)
        self.assertNotIn("Saved category", new.help_text)

    def test_failed_submission_keeps_original_classification_for_revert(self):
        self.article.biascategory = "Historical"
        self.article.biasjustification = 'Saved "reason" <old>'
        form = ArticleAdminForm({
            "title": "x" * 256, "ispolitical": "false",
            "biascategory": "Neutral", "biasjustification": "Proposed",
        }, instance=self.article)
        self.assertIn("title", form.errors)
        self.assertEqual(form["biascategory"].value(), "Neutral")
        self.assertEqual(form["biasjustification"].value(), "Proposed")
        attrs = form.fields["biascategory"].widget.attrs
        self.assertEqual(attrs["data-saved-category"], "Historical")
        self.assertEqual(attrs["data-saved-political"], "true")
        self.assertEqual(attrs["data-saved-justification"], 'Saved "reason" <old>')
        self.assertIn("Saved &quot;reason&quot; &lt;old&gt;", str(form["biascategory"]))

    def test_existing_unclassified_article_has_blank_revert_values(self):
        form = ArticleAdminForm(instance=Article(pk=5))
        attrs = form.fields["biascategory"].widget.attrs
        self.assertEqual(attrs["data-saved-category"], "")
        self.assertEqual(attrs["data-saved-political"], "unknown")
        self.assertEqual(attrs["data-saved-justification"], "")

    def test_saved_help_escapes_legacy_values_and_labels_unknowns(self):
        self.article.biascategory = "<legacy>"
        self.article.ispolitical = None
        help_text = ArticleAdminForm(instance=self.article).fields["biascategory"].help_text
        self.assertIn("&lt;legacy&gt; (Is political: Unknown)", help_text)
        self.article.biascategory = None
        self.article.ispolitical = False
        help_text = ArticleAdminForm(instance=self.article).fields["biascategory"].help_text
        self.assertIn("Unclassified (Is political: No)", help_text)

    def test_unclassified_allowed_for_every_context(self):
        for setting in ("true", "false", "unknown"):
            form = ArticleAdminForm({"ispolitical": setting, "biascategory": ""})
            self.assertTrue(form.is_valid(), form.errors)
            self.assertIsNone(form.cleaned_data["biascategory"])

    def test_hash_is_read_only_on_add_and_edit(self):
        self.assertIn("hash", self.admin.readonly_fields)
        self.assertIsNone(self.submit(hash="forged").hash)
        self.article.hash = "original"
        self.assertEqual(self.submit(self.article, hash="forged").hash, "original")

    def test_read_only_provenance_ignores_forged_values(self):
        forged = dict(added_by_user=7, classified_by_user=7, biassource="manual",
                      biasconfidence=1, aibiasscore=0.99)
        for name in forged:
            self.assertIn(name, self.admin.readonly_fields)
            self.assertNotIn(name, ArticleAdminForm.base_fields)
        self.assertIsNone(self.submit(**forged).aibiasscore)
        article = self.submit(self.article, **forged)
        self.assertEqual(article.added_by_user_id, 2)
        self.assertEqual(article.classified_by_user_id, 3)
        self.assertEqual(article.biassource, "previous-model")
        self.assertEqual(article.biasconfidence, 0.8)
        self.assertEqual(article.aibiasscore, 0.35)
        self.assertEqual(article.biasjustification, "Original assessment")

    def test_category_change_replaces_ai_provenance(self):
        article = self.submit(self.article, biascategory="Center", aibiasscore=0.99)
        self.assertEqual(article.added_by_user_id, 2)
        self.assertEqual(article.classified_by_user, self.request.user)
        self.assertEqual(article.biassource, "manual")
        self.assertIsNone(article.aibiasscore)
        self.assertIsNone(article.biasconfidence)
        self.assertIsNone(article.biasjustification)

    def test_context_change_keeps_new_justification(self):
        self.article.biascategory = "Unclear"
        article = self.submit(self.article, ispolitical="false", biasjustification="Manual assessment")
        self.assertEqual(article.biassource, "manual")
        self.assertEqual(article.classified_by_user, self.request.user)
        self.assertIsNone(article.aibiasscore)
        self.assertIsNone(article.biasconfidence)
        self.assertEqual(article.biasjustification, "Manual assessment")

    def test_browser_line_endings_do_not_turn_ai_text_into_manual_justification(self):
        self.article.biasjustification = "First line\nSecond line"
        article = self.submit(
            self.article, biascategory="Center", biasjustification="First line\r\nSecond line"
        )
        self.assertIsNone(article.biasjustification)

    def test_direct_add_with_and_without_classification(self):
        article = self.submit(biascategory="Neutral", ispolitical="false")
        self.assertEqual(article.added_by_user, self.request.user)
        self.assertEqual(article.classified_by_user, self.request.user)
        self.assertEqual(article.biassource, "manual")
        blank = self.submit(biascategory="", ispolitical="unknown")
        self.assertIsNone(blank.biascategory)
        self.assertIsNone(blank.biassource)
        self.assertIsNone(blank.classified_by_user)

    def test_clearing_classification_removes_stale_attribution(self):
        article = self.submit(self.article, biascategory="")
        self.assertIsNone(article.biassource)
        self.assertIsNone(article.classified_by_user_id)
        self.assertIsNone(article.aibiasscore)
        self.assertIsNone(article.biasconfidence)
        self.assertIsNone(article.biasjustification)
        self.assertEqual(article.added_by_user_id, 2)
