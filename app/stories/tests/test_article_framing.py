from unittest.mock import patch

from django.contrib import admin
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import ValidationError
from django.test import RequestFactory, SimpleTestCase
from pydantic import ValidationError as ResponseValidationError

from stories.models import Article
from stories.services.bias_classifier import ArticleBias
from stories.services.story_manager import get_or_classify_article_bias


class ArticleFramingTests(SimpleTestCase):
    def test_article_fields_map_to_nullable_postgresql_columns(self):
        self.assertFalse(Article._meta.managed)
        for name, column, field_type in (
            ("biasconfidence", "biasConfidence", "FloatField"),
            ("ispolitical", "isPolitical", "BooleanField"),
            ("biasjustification", "biasJustification", "TextField"),
        ):
            with self.subTest(name=name):
                field = Article._meta.get_field(name)
                self.assertEqual(field.column, column)
                self.assertEqual(field.get_internal_type(), field_type)
                self.assertTrue(field.null)
                self.assertFalse(field.has_default())

    def test_confidence_validation(self):
        field = Article._meta.get_field("biasconfidence")
        for valid in (None, 0.0, 0.5, 1.0):
            with self.subTest(valid=valid):
                self.assertEqual(field.clean(valid, Article()), valid)
        for invalid in (-0.01, 1.01, float("nan"), float("inf"), -float("inf")):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValidationError):
                    field.clean(invalid, Article())

    def test_article_admin_exposes_optional_framing_metadata(self):
        request = RequestFactory().get("/admin/stories/article/add/")
        request.user = AnonymousUser()
        form = admin.site.get_model_admin(Article).get_form(request)
        for field in ("biasconfidence", "ispolitical", "biasjustification"):
            with self.subTest(field=field):
                self.assertIsNone(getattr(Article(), field))
                self.assertFalse(form.base_fields[field].required)

        political = form.base_fields["ispolitical"]
        self.assertIsNone(political.clean(""))
        self.assertIs(political.clean("False"), False)
        self.assertIs(political.clean("True"), True)

    def test_classifier_response_supports_political_articles_with_unclear_framing(self):
        response = {
            "label": "Unclear",
            "confidence": 1.0,
            "is_political": True,
            "justification": "The article covers politics outside the supported context.",
        }
        self.assertIs(ArticleBias.model_validate(response).is_political, True)

        for confidence in (-0.01, 1.01, float("nan")):
            with self.subTest(confidence=confidence):
                with self.assertRaises(ResponseValidationError):
                    ArticleBias.model_validate({**response, "confidence": confidence})

    @patch("stories.services.story_manager.find_existing_article")
    @patch("stories.services.story_manager.classify_article")
    def test_reusing_labeled_article_preserves_unknown_metadata(
        self, classify, find_article,
    ):
        find_article.return_value = Article(biascategory="Center")
        self.assertIsNone(get_or_classify_article_bias({"text": "Article body"}))
        classify.assert_not_called()

    @patch("stories.services.story_manager.find_existing_article", return_value=None)
    @patch("stories.services.story_manager.classify_article", side_effect=ValueError)
    def test_classification_failure_leaves_assessment_unset(self, classify, find_article):
        with self.assertLogs("stories.services.story_manager", level="WARNING"):
            result = get_or_classify_article_bias({"title": "Headline", "text": "Body"})
        self.assertIsNone(result)
        classify.assert_called_once_with(title="Headline", text="Body")
