from unittest.mock import Mock, call, patch

from django.contrib.admin import AdminSite
from django.core.exceptions import PermissionDenied
from django.db import connections
from django.db.utils import ConnectionHandler
from django.test import RequestFactory, SimpleTestCase

from stories.admin import PublisherAdmin, PublisherLogoFilter
from stories.services.publisher_logo import LogoIssue, LogoResult
from stories.models import Publisher


class PublisherLogoAdminTests(SimpleTestCase):
    def setUp(self):
        # Exercise the action's actual conditional UPDATE on disposable rows only.
        alias = "publisher_logo_tests"
        db = ConnectionHandler({
            "default": {},
            alias: {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"},
        })[alias]
        connections[alias] = db
        self.addCleanup(connections.__delitem__, alias)
        self.addCleanup(db.close)
        with db.schema_editor() as editor:
            editor.create_model(Publisher)
        self.publishers = Publisher.objects.using(alias).all()
        self.admin = PublisherAdmin(Publisher, AdminSite())
        self.admin.message_user = Mock()
        self.request = RequestFactory().post("/")
        self.request.user = Mock()
        self.request.user.has_perm.return_value = True
        discovery = patch("stories.admin.discover_publisher_logo_result")
        self.discover = discovery.start()
        self.addCleanup(discovery.stop)
        self.discover.return_value = LogoResult(url="https://cdn.example/favicon.png")

    def test_add_and_change_field_order(self):
        for obj in (None, Publisher(pk=1)):
            with self.subTest(change=obj is not None):
                form = self.admin.get_form(self.request, obj, change=obj is not None)
                self.assertEqual(list(form.base_fields), [
                    "name", "city", "region", "country",
                    "landingpage", "logourl", "biascategory", "biassource",
                ])

    def create(self, pk, **fields):
        fields.setdefault("landingpage", f"https://news{pk}.example/")
        return self.publishers.create(pk=pk, name=f"Publisher {pk}", **fields)

    def feedback(self):
        return "\n".join(c.args[1] for c in self.admin.message_user.call_args_list)

    def test_filter_and_indicator_agree_without_discovery(self):
        self.assertIn(PublisherLogoFilter, self.admin.list_filter)
        self.assertIn("has_logo", self.admin.list_display)
        for pk, url in enumerate((None, "", "  ", "broken", "https://cdn.example/icon"), 1):
            publisher = self.create(pk, logourl=url)
            self.assertEqual(self.admin.has_logo(publisher), pk >= 4)
        for value, ids in [("present", [4, 5]), ("missing", [1, 2, 3])]:
            sidebar = PublisherLogoFilter(self.request, {"logo": [value]}, Publisher, self.admin)
            filtered = sidebar.queryset(self.request, self.publishers)
            self.assertCountEqual(filtered.values_list("pk", flat=True), ids)
        self.discover.assert_not_called()

    def test_each_issue_names_the_affected_publisher_without_retrying(self):
        for pk in range(1, 4):
            self.create(pk)
        self.discover.side_effect = [
            LogoResult(issue=LogoIssue.UNSAFE),
            LogoResult(issue=LogoIssue.TIMEOUT),
            LogoResult(issue=LogoIssue.BUSY),
        ]
        self.run_action(failed=2, deferred=1)
        self.assertEqual(self.discover.call_count, 3)
        self.assertIn("Unsafe destination: Publisher 1", self.feedback())
        self.assertIn("Lookup timed out: Publisher 2", self.feedback())
        self.assertIn("Discovery service busy: Publisher 3", self.feedback())

    def run_action(self, discovered=0, skipped=0, failed=0, deferred=0, selection=None):
        self.admin.discover_missing_logos(
            self.request, self.publishers if selection is None else selection
        )
        self.assertEqual(
            self.admin.message_user.call_args.args[1],
            f"Logos: {discovered} discovered, {skipped} skipped, {failed} failed, "
            f"{deferred} deferred.",
        )

    def test_only_selected_publisher_is_updated_and_rerun_skips_it(self):
        self.create(1)
        self.create(2)
        selected = self.publishers.filter(pk=1)
        self.run_action(discovered=1, selection=selected)
        self.assertEqual(selected.get().logourl, self.discover.return_value.url)
        self.assertIsNone(self.publishers.get(pk=2).logourl)
        self.run_action(skipped=1, selection=selected)
        self.discover.assert_called_once_with("https://news1.example/")

    def test_missing_landing_pages_and_existing_logos_do_not_use_batch_slots(self):
        for pk, landingpage in enumerate((None, "", "  "), 1):
            self.create(pk, landingpage=landingpage)
        self.create(4, logourl="broken manual value")
        self.create(5, logourl="https://existing.example/logo")
        self.create(6, logourl="")
        self.create(7, logourl="  ")
        self.run_action(discovered=2, skipped=5)
        self.assertIn("Missing landing URL: Publisher 1, Publisher 2, Publisher 3", self.feedback())
        self.assertEqual(self.discover.call_args_list, [
            call("https://news6.example/"), call("https://news7.example/"),
        ])
        self.assertEqual(self.publishers.get(pk=4).logourl, "broken manual value")
        self.assertEqual(self.publishers.get(pk=5).logourl, "https://existing.example/logo")

    def test_failure_and_exception_do_not_stop_next_lookup(self):
        for pk in range(1, 4):
            self.create(pk)
        self.discover.side_effect = [LogoResult(issue=LogoIssue.NO_ICON), RuntimeError("10.1.2.3 SECRET"),
                                     LogoResult(url="https://cdn.example/icon.png")]
        with self.assertLogs("stories.admin", level="WARNING"):
            self.run_action(failed=2, discovered=1)
        self.assertIn("No usable icon: Publisher 1", self.feedback())
        self.assertIn("Discovery failed: Publisher 2", self.feedback())
        self.assertNotIn("10.1.2.3", self.feedback())
        self.assertNotIn("SECRET", self.feedback())
        self.assertEqual(list(self.publishers.order_by("pk").values_list("logourl", flat=True)),
                         [None, None, "https://cdn.example/icon.png"])

    def test_invalid_page_and_invalid_result_are_not_saved(self):
        self.create(1, landingpage="not a URL")
        self.create(2)
        self.discover.return_value = LogoResult(url="javascript:invalid")
        self.run_action(failed=2)
        self.assertIn("Invalid landing URL: Publisher 1", self.feedback())
        self.discover.assert_called_once_with("https://news2.example/")
        self.assertFalse(self.publishers.exclude(logourl=None).exists())

    def test_change_permission_required_for_action_and_direct_invocation(self):
        self.create(1)
        self.assertIn("discover_missing_logos", self.admin.get_actions(self.request))
        self.request.user.has_perm.return_value = False
        self.assertNotIn("discover_missing_logos", self.admin.get_actions(self.request))
        with self.assertRaises(PermissionDenied):
            self.admin.discover_missing_logos(self.request, self.publishers)
        self.discover.assert_not_called()

    def test_object_permission_is_checked_before_lookup(self):
        self.create(1)
        with patch.object(self.admin, "has_change_permission", side_effect=[True, False]):
            self.run_action(skipped=1)
        self.discover.assert_not_called()

    def test_concurrent_edits_are_preserved(self):
        for pk in range(1, 4):
            self.create(pk)

        def edit_during_discovery(page):
            changes = {
                "https://news1.example/": {"logourl": "https://manual.example/icon"},
                "https://news2.example/": {"landingpage": "https://new.example/"},
                "https://news3.example/": {"name": "Edited name"},
            }
            self.publishers.filter(landingpage=page).update(**changes[page])
            return LogoResult(url="https://cdn.example/icon")

        self.discover.side_effect = edit_during_discovery
        self.run_action(discovered=1, skipped=2)
        self.assertEqual(self.publishers.get(pk=1).logourl, "https://manual.example/icon")
        self.assertIsNone(self.publishers.get(pk=2).logourl)
        self.assertEqual(self.publishers.get(pk=3).name, "Edited name")
        self.assertEqual(self.publishers.get(pk=3).logourl, "https://cdn.example/icon")

    def test_batch_limit_defers_remaining_publishers_until_rerun(self):
        for pk in range(1, 6):
            self.create(pk)
        self.run_action(discovered=3, deferred=2)
        self.assertIn("Batch limit reached: Publisher 4, Publisher 5", self.feedback())
        self.assertEqual(self.discover.call_count, 3)
        self.run_action(discovered=2, skipped=3)
        self.assertEqual(self.discover.call_count, 5)

    @patch("stories.admin.monotonic", side_effect=[0, 0, 7])
    def test_budget_reserves_full_lookup_timeout(self, clock):
        self.create(1)
        self.create(2)
        self.run_action(discovered=1, deferred=1)
        self.assertIn("Request time limit: Publisher 2", self.feedback())
        self.discover.assert_called_once()
        self.assertIsNone(self.publishers.get(pk=2).logourl)
