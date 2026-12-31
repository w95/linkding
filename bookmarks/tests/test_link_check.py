import socket
from unittest import mock

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from huey.contrib.djhuey import HUEY as huey
from rest_framework import status

from bookmarks import queries
from bookmarks.models import Bookmark, BookmarkSearch, GlobalSettings
from bookmarks.services import bookmarks, http_client, importer, link_checker, tasks
from bookmarks.tests.helpers import (
    BookmarkFactoryMixin,
    HtmlTestMixin,
    LinkdingApiTestCase,
)


def response(status_code):
    result = mock.MagicMock(status_code=status_code)
    result.__enter__.return_value = result
    return result


class LinkCheckerTestCase(TestCase, BookmarkFactoryMixin):
    def setUp(self):
        head_patcher = mock.patch.object(http_client, "head")
        get_patcher = mock.patch.object(http_client, "get")
        self.mock_head = head_patcher.start()
        self.mock_get = get_patcher.start()
        self.addCleanup(mock.patch.stopall)

    def check(self, head, get=None, url="https://example.com"):
        for method, outcome in ((self.mock_head, head), (self.mock_get, get)):
            method.side_effect = outcome if isinstance(outcome, Exception) else None
            method.return_value = (
                None if isinstance(outcome, Exception) else response(outcome)
            )
        return link_checker.check_url(url)

    def test_successful_head_request(self):
        self.assertEqual(self.check(200), "ok")
        self.mock_get.assert_not_called()
        kwargs = self.mock_head.call_args.kwargs
        self.assertEqual(kwargs["timeout"], 10)
        self.assertTrue(kwargs["allow_redirects"])
        self.assertIn("User-Agent", kwargs["headers"])

    def test_get_decides_when_head_is_not_successful(self):
        for head in (404, 405, 500, http_client.RequestException()):
            self.assertEqual(self.check(head, 200), "ok")
        self.assertTrue(self.mock_get.call_args.kwargs["stream"])

    def test_status_codes(self):
        for code in (404, 410):
            self.assertEqual(self.check(code, code), "broken")
        for code in (304, 400, 401, 403, 429, 500, 502, 503):
            self.assertEqual(self.check(code, code), "unknown")

    def test_errors_are_unknown(self):
        errors = [
            http_client.RequestException(),
            http_client.ConnectionError(),
            http_client.BlockedAddressError("localhost", "127.0.0.1"),
            TimeoutError(),
            UnicodeError(),
            ValueError(),
        ]
        for error in errors:
            self.assertEqual(self.check(error, error), "unknown")

    def test_other_schemes_are_not_requested(self):
        for url in ("ftp://example.com", "mailto:a@example.com", "http://[invalid"):
            self.assertEqual(self.check(200, url=url), "unknown")
        self.mock_head.assert_not_called()
        self.mock_get.assert_not_called()

    def test_check_bookmark_only_changes_link_fields(self):
        bookmark = self.setup_bookmark()
        modified = bookmark.date_modified
        self.mock_head.return_value = response(200)

        link_checker.check_bookmark(bookmark)

        bookmark.refresh_from_db()
        self.assertEqual(bookmark.link_status, "ok")
        self.assertIsNotNone(bookmark.link_checked_at)
        self.assertEqual(bookmark.date_modified, modified)

    def test_check_bookmark_discards_result_if_url_changed(self):
        bookmark = self.setup_bookmark()

        def change_url(*args, **kwargs):
            Bookmark.objects.filter(pk=bookmark.pk).update(url="https://other.com")
            return response(200)

        self.mock_head.side_effect = change_url
        link_checker.check_bookmark(bookmark)

        bookmark.refresh_from_db()
        self.assertIsNone(bookmark.link_status)


class LinkCheckerNameResolutionTestCase(TestCase):
    def check_with_resolver_error(self, errno):
        error = socket.gaierror(errno, "resolver error")
        with mock.patch("socket.getaddrinfo", side_effect=error):
            return link_checker.check_url("https://does-not-exist.example")

    def test_unknown_name_is_broken(self):
        self.assertEqual(self.check_with_resolver_error(socket.EAI_NONAME), "broken")

    def test_temporary_failure_is_unknown(self):
        self.assertEqual(self.check_with_resolver_error(socket.EAI_AGAIN), "unknown")


class BookmarkUrlChangeTestCase(TestCase, BookmarkFactoryMixin):
    def setup_checked_bookmark(self):
        bookmark = self.setup_bookmark(url="https://example.com/a")
        Bookmark.objects.filter(pk=bookmark.pk).update(
            link_status="broken", link_checked_at=timezone.now()
        )
        return Bookmark.objects.get(pk=bookmark.pk)

    def assertLinkStatus(self, bookmark, expected):
        bookmark = Bookmark.objects.get(pk=bookmark.pk)
        self.assertEqual(bookmark.link_status, expected)
        self.assertEqual(bookmark.link_checked_at is None, expected is None)

    def test_changing_url_clears_status(self):
        bookmark = self.setup_checked_bookmark()
        bookmark.url = "https://example.com/b"
        bookmark.save(update_fields=["url"])
        self.assertLinkStatus(bookmark, None)

    def test_other_changes_keep_status(self):
        bookmark = self.setup_checked_bookmark()
        bookmark.title = "New"
        bookmark.save()
        self.assertLinkStatus(bookmark, "broken")
        bookmark.url = "https://example.com/b"
        bookmark.save(update_fields=["title"])
        self.assertLinkStatus(bookmark, "broken")

    def test_edit_form(self):
        bookmark = self.setup_checked_bookmark()
        self.client.force_login(self.user)
        self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]),
            {"url": "https://example.com/b", "tag_string": ""},
        )
        self.assertLinkStatus(bookmark, None)

    def test_import(self):
        bookmark = self.setup_checked_bookmark()
        html = '<DL><p><DT><A HREF="{}">Title</A></DL>'

        importer.import_netscape_html(html.format(bookmark.url), self.user)
        self.assertLinkStatus(bookmark, "broken")

        importer.import_netscape_html(html.format(bookmark.url + "/"), self.user)
        self.assertLinkStatus(bookmark, None)


class LinkCheckApiTestCase(LinkdingApiTestCase, BookmarkFactoryMixin):
    def url(self, bookmark):
        return f"/api/bookmarks/{bookmark.id}/check_link/"

    def detail_url(self, bookmark):
        return reverse("linkding:bookmark-detail", args=[bookmark.id])

    @override_settings(LD_DISABLE_BACKGROUND_TASKS=True)
    def test_check_link(self):
        self.authenticate()
        bookmark = self.setup_bookmark()
        modified = bookmark.date_modified

        with mock.patch.object(link_checker, "check_url", return_value="broken"):
            data = self.post(self.url(bookmark), expected_status_code=200).data

        self.assertEqual(data["link_status"], "broken")
        self.assertIsNotNone(data["link_checked_at"])
        bookmark.refresh_from_db()
        self.assertEqual(bookmark.date_modified, modified)

    def test_check_link_permissions(self):
        other = self.setup_bookmark(user=self.setup_user(), shared=True)
        with mock.patch.object(link_checker, "check_url") as mock_check:
            self.post(self.url(other), expected_status_code=401)
            self.authenticate()
            self.post(self.url(other), expected_status_code=404)
            self.patch(
                self.detail_url(other),
                {"link_status": "ok"},
                expected_status_code=404,
            )
        mock_check.assert_not_called()

    def test_patch_link_status(self):
        self.authenticate()
        bookmark = self.setup_bookmark()

        data = self.patch(self.detail_url(bookmark), {"link_status": "broken"}).data
        self.assertEqual(data["link_status"], "broken")
        self.assertIsNotNone(data["link_checked_at"])

        data = self.patch(self.detail_url(bookmark), {"link_status": None}).data
        self.assertIsNone(data["link_status"])
        self.assertIsNone(data["link_checked_at"])

        for value in ("", "dead", 1):
            self.patch(
                self.detail_url(bookmark),
                {"link_status": value},
                expected_status_code=status.HTTP_400_BAD_REQUEST,
            )
        response = self.client.patch(
            self.detail_url(bookmark), {"link_status": ""}, format="multipart"
        )
        self.assertEqual(response.status_code, 400)

    def test_patch_url(self):
        self.authenticate()
        bookmark = self.setup_bookmark()
        url = self.detail_url(bookmark)
        self.patch(url, {"link_status": "broken"})

        data = self.patch(url, {"url": "https://example.com/new"}).data
        self.assertIsNone(data["link_status"])

        data = self.patch(
            url, {"url": "https://example.com/newer", "link_status": "ok"}
        ).data
        self.assertEqual(data["link_status"], "ok")

    def test_create_ignores_link_status(self):
        self.authenticate()
        data = self.post(
            reverse("linkding:bookmark-list") + "?disable_scraping",
            {"url": "https://example.com", "link_status": "broken"},
            expected_status_code=201,
        ).data
        self.assertIsNone(data["link_status"])


class BrokenSearchTestCase(LinkdingApiTestCase, BookmarkFactoryMixin, HtmlTestMixin):
    def setUp(self):
        self.user = self.get_or_create_test_user()
        self.other = self.setup_user(enable_sharing=True, enable_public_sharing=True)
        self.broken = self.setup_bookmark(shared=True, unread=True)
        self.fine = self.setup_bookmark(shared=True)
        self.other_broken = self.setup_bookmark(user=self.other, shared=True)
        Bookmark.objects.filter(pk__in=[self.broken.pk, self.other_broken.pk]).update(
            link_status="broken", link_checked_at=timezone.now()
        )
        self.user.profile.enable_sharing = True
        self.user.profile.enable_public_sharing = True
        self.user.profile.save()

    def search(self, q):
        return list(
            queries.query_bookmarks(
                self.user, self.user.profile, BookmarkSearch(q=q)
            ).order_by("id")
        )

    def test_search(self):
        for legacy in (False, True):
            self.user.profile.legacy_search = legacy
            self.assertEqual(self.search("!broken"), [self.broken])
            self.assertEqual(self.search("!broken !unread"), [self.broken])
            self.assertEqual(self.search("!broken !untagged nothing"), [])
        self.user.profile.legacy_search = False
        self.assertEqual(self.search("not !broken"), [self.fine])

    def test_delete_all_broken_with_legacy_search(self):
        self.user.profile.legacy_search = True
        self.user.profile.save()
        self.client.force_login(self.user)

        for q in ["!Broken", "!BROKEN", "!broken\t!unread"]:
            with self.subTest(q=q):
                self.assertEqual(self.search(q), [self.broken])

        url = reverse("linkding:bookmarks.index.action") + "?q=%21Broken"
        self.client.post(
            url,
            {
                "bulk_execute": "",
                "bulk_action": "bulk_delete",
                "bulk_select_across": "on",
            },
        )
        self.assertFalse(Bookmark.objects.filter(pk=self.broken.pk).exists())
        self.assertTrue(Bookmark.objects.filter(pk=self.fine.pk).exists())

    def test_shared_api(self):
        url = reverse("linkding:bookmark-shared")
        # Visitors use the profile of a real user
        settings = GlobalSettings.get()
        settings.guest_profile_user = self.other
        settings.save()

        for legacy in (False, True):
            self.other.profile.legacy_search = legacy
            self.other.profile.save()
            data = self.get(url + "?q=!broken").data
            self.assertEqual(data["results"], [])
        results = self.get(url).data["results"]
        self.assertEqual({r["link_status"] for r in results}, {None})
        self.assertEqual({r["link_checked_at"] for r in results}, {None})
        page = self.client.get(reverse("linkding:bookmarks.shared"))
        self.assertNotIn("Broken link", page.content.decode())

        self.authenticate()
        self.client.force_login(self.user)
        data = self.get(url + "?q=!broken").data
        self.assertEqual([r["id"] for r in data["results"]], [self.broken.id])

    def test_list_mark(self):
        self.client.force_login(self.user)
        for name, expected in (("index", 1), ("shared", 1), ("archived", 0)):
            page = self.client.get(reverse(f"linkding:bookmarks.{name}"))
            self.assertEqual(page.content.decode().count("Broken link"), expected)


@override_settings(LD_DISABLE_BACKGROUND_TASKS=False)
class BulkCheckLinksTestCase(TestCase, BookmarkFactoryMixin):
    def setUp(self):
        huey.immediate = True
        self.addCleanup(setattr, huey, "immediate", False)
        self.client.force_login(self.get_or_create_test_user())
        self.own = self.setup_numbered_bookmarks(3)
        self.other = self.setup_bookmark(user=self.setup_user())

    def bulk_check(self, data):
        self.client.post(
            reverse("linkding:bookmarks.index.action"),
            {"bulk_action": "bulk_check_links", "bulk_execute": "", **data},
        )

    def checked_ids(self):
        return set(
            Bookmark.objects.exclude(link_status=None).values_list("id", flat=True)
        )

    def test_check_selected_bookmarks(self):
        with mock.patch.object(link_checker, "check_url", return_value="ok"):
            self.bulk_check({"bookmark_id": [self.own[0].id, self.other.id]})
        self.assertEqual(self.checked_ids(), {self.own[0].id})

    def test_check_all_bookmarks(self):
        with mock.patch.object(link_checker, "check_url", return_value="ok"):
            self.bulk_check({"bulk_select_across": "on"})
        self.assertEqual(self.checked_ids(), {b.id for b in self.own})

    def test_enqueues_one_task(self):
        with mock.patch.object(tasks, "_schedule_link_checks_task") as mock_task:
            self.bulk_check({"bulk_select_across": "on"})
        mock_task.assert_called_once()

    def test_task_priority_and_deleted_bookmark(self):
        self.assertEqual(tasks._check_link_task.task_class.default_priority, -1)
        with mock.patch.object(link_checker, "check_url") as mock_check:
            tasks._check_link_task(999999)
        mock_check.assert_not_called()

    @override_settings(LD_DISABLE_BACKGROUND_TASKS=True)
    def test_background_tasks_disabled(self):
        with mock.patch.object(tasks, "_schedule_link_checks_task") as mock_task:
            bookmarks.check_bookmark_links([self.own[0].id], self.user)
        mock_task.assert_not_called()
        page = self.client.get(reverse("linkding:bookmarks.index"))
        self.assertNotIn("bulk_check_links", page.content.decode())
