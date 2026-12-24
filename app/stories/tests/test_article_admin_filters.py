from django.contrib.admin import AdminSite
from django.contrib.auth import get_user_model
from django.db import connections
from django.db.utils import ConnectionHandler
from django.template.loader import render_to_string
from django.test import RequestFactory, SimpleTestCase

from stories.admin import ArticleAdmin, ArticlePublisherFilter
from stories.models import Article, Publisher


class ArticleAdminFilterTests(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Use disposable tables for the unmanaged article and publisher models.
        alias = "article_filters"
        db = ConnectionHandler({
            "default": {},
            alias: {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        })[alias]
        connections[alias] = db
        cls.addClassCleanup(connections.__delitem__, alias)
        cls.addClassCleanup(db.close)
        User = get_user_model()
        with db.schema_editor() as editor:
            for model in (User, Publisher, Article):
                editor.create_model(model)
        for pk, name in enumerate(["writer", "editor", "unused"], 1):
            User.objects.using(alias).create(pk=pk, username=name)
        cls.articles = Article.objects.using(alias).order_by("pk")
        for pk, added, classified, source, category, political, paywalled in [
            (1, 1, 2, "manual", "Left", True, False),
            (2, 1, None, "model-A", "Neutral", False, True),
            (3, None, None, None, None, None, None),
            (4, None, None, "", "", False, None),
            (5, 1, 2, "manual", "Unclear", None, None),
        ]:
            cls.articles.create(
                pk=pk, added_by_user_id=added, classified_by_user_id=classified,
                biassource=source, biascategory=category, ispolitical=political,
                ispaywalled=paywalled,
            )

    def test_paywall_status_round_trips_all_three_values(self):
        self.assertEqual(list(self.articles.values_list("ispaywalled", flat=True)),
                         [False, True, None, None, None])

    def setUp(self):
        self.request = RequestFactory().get("/")
        self.admin = ArticleAdmin(Article, AdminSite())
        self.admin.get_queryset = lambda request: self.articles.all()
        self.filters = {f.parameter_name: f for f in self.admin.list_filter if callable(f)}

    def sidebar(self, name, value=None):
        params = {} if value is None else {name: [value]}
        return self.filters[name](self.request, params, Article, self.admin)

    def ids(self, **params):
        articles = self.articles.all()
        for name, value in params.items():
            articles = self.sidebar(name, value).queryset(self.request, articles)
        return list(articles.values_list("pk", flat=True))

    def test_sidebar_choices_are_distinct_and_role_specific(self):
        self.assertEqual(self.admin.list_filter[:3], (
            ("publisherid", ArticlePublisherFilter), "datepublished", "dateaccessed",
        ))
        self.assertEqual([f.title for f in self.filters.values()], [
            "Added by user", "Classified by user", "Bias source", "Bias category", "Is political",
            "Paywalled",
        ])
        for name, options in {
            "added_by_user": [("1", "writer"), ("unknown", "Unknown")],
            "classified_by_user": [("2", "editor"), ("unknown", "Unknown")],
            "bias_source": [("value:manual", "manual"), ("value:model-A", "model-A"),
                            ("missing", "Unknown")],
        }.items():
            self.assertCountEqual(self.sidebar(name).lookup_choices, options)
        self.assertIn(("missing", "Unclassified"), self.sidebar("bias_category").lookup_choices)

    def test_publisher_filter_starts_collapsed_unless_active(self):
        context = {
            "title": "Publisher",
            "choices": [{"display": "Local News", "query_string": "?publisherid__publisherid__exact=1"}],
            "spec": {"used_parameters": {}},
        }
        html = render_to_string(ArticlePublisherFilter.template, context)
        self.assertIn('<details data-filter-title="Publisher">', html)
        self.assertIn("By Publisher", html)
        self.assertIn('href="?publisherid__publisherid__exact=1"', html)
        context["spec"]["used_parameters"] = {"publisherid__publisherid__exact": ["1"]}
        self.assertIn(' open>', render_to_string(ArticlePublisherFilter.template, context))

    def test_missing_values_and_nullable_political_status(self):
        self.assertEqual(self.ids(added_by_user="unknown"), [3, 4])
        self.assertEqual(self.ids(classified_by_user="unknown"), [2, 3, 4])
        self.assertEqual(self.ids(bias_source="missing"), [3, 4])
        self.assertEqual(self.ids(bias_category="missing"), [3, 4])
        self.assertEqual(self.ids(is_political="unknown"), [3, 5])
        self.assertEqual(self.ids(is_political="no"), [2, 4])
        self.assertEqual(self.ids(is_political="yes"), [1])

    def test_paywall_column_and_filter(self):
        self.assertIn("paywall_status", self.admin.list_display)
        self.assertEqual(self.admin.paywall_status.admin_order_field, "ispaywalled")
        self.assertEqual([self.admin.paywall_status(obj) for obj in self.articles],
                         ["No", "Yes", "Unknown", "Unknown", "Unknown"])
        self.assertEqual(self.ids(is_paywalled="yes"), [2])
        self.assertEqual(self.ids(is_paywalled="no"), [1])
        self.assertEqual(self.ids(is_paywalled="unknown"), [3, 4, 5])

    def test_filters_combine_without_duplicate_articles(self):
        self.assertEqual(self.ids(added_by_user="1", classified_by_user="2"), [1, 5])
        self.assertEqual(self.ids(bias_source="value:manual", bias_category="value:Left"), [1])
        self.assertEqual(self.ids(bias_source="value:model-A", is_political="yes"), [])
