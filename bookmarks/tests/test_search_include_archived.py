from django.test import TestCase
from django.urls import reverse

from bookmarks.models import Bookmark, BookmarkSearch
from bookmarks.tests.helpers import (
    BookmarkFactoryMixin,
    BookmarkListTestMixin,
    LinkdingApiTestCase,
    TagCloudTestMixin,
)

OTHER_VALUES = [None, "", "off", "yes", "INCLUDE", "1"]


class SearchIncludeArchivedModelTestCase(TestCase):
    def test_should_normalise_archived(self):
        for value in OTHER_VALUES:
            search = BookmarkSearch(archived=value)
            self.assertEqual(search.archived, "off")
            self.assertEqual(search.query_params, {})

        search = BookmarkSearch(archived="include")
        self.assertEqual(search.query_params, {"archived": "include"})

    def test_should_not_be_a_preference(self):
        search = BookmarkSearch(archived="include")

        self.assertNotIn("archived", search.preferences_dict)
        self.assertFalse(search.has_modified_preferences)


class SearchIncludeArchivedViewTestCase(
    TestCase, BookmarkFactoryMixin, BookmarkListTestMixin, TagCloudTestMixin
):
    def setUp(self) -> None:
        self.client.force_login(self.get_or_create_test_user())
        self.url = reverse("linkding:bookmarks.index")

    def titles(self, response):
        soup = self.make_soup(response.content.decode())
        return [
            span.text.strip() for span in soup.select("ul.bookmark-list .title a span")
        ]

    def labelled_titles(self, response):
        soup = self.make_soup(response.content.decode())
        return [
            label.parent.select_one("a span").text.strip()
            for label in soup.select(".title .archived-label")
        ]

    def options(self, response):
        soup = self.make_soup(response.content.decode())
        return [o["value"] for o in soup.select("select[name='bulk_action'] option")]

    def setup_mixed(self):
        other_user = self.setup_user()
        tag = self.setup_tag(name="active-tag")
        archived_tag = self.setup_tag(name="archived-tag")
        active = self.setup_bookmark(title="foo active", tags=[tag])
        archived = self.setup_bookmark(
            title="foo archived", is_archived=True, tags=[archived_tag]
        )
        other = [
            self.setup_bookmark(title="foo other", user=other_user),
            self.setup_bookmark(
                title="foo other archived",
                user=other_user,
                is_archived=True,
                shared=True,
            ),
        ]
        return active, archived, other

    def test_should_include_archived_only_when_requested(self):
        self.setup_mixed()

        response = self.client.get(self.url + "?q=foo&archived=include")
        self.assertCountEqual(self.titles(response), ["foo active", "foo archived"])
        self.assertEqual(self.labelled_titles(response), ["foo archived"])

        for value in OTHER_VALUES:
            query = "" if value is None else f"?archived={value}"
            response = self.client.get(self.url + query)
            self.assertEqual(self.titles(response), ["foo active"])
            self.assertEqual(self.labelled_titles(response), [])
            self.assertNotIn("bulk_unarchive", self.options(response))

    def test_should_keep_archived_page_unchanged(self):
        self.setup_mixed()

        response = self.client.get(
            reverse("linkding:bookmarks.archived") + "?archived=include"
        )

        self.assertEqual(self.titles(response), ["foo archived"])
        self.assertEqual(self.labelled_titles(response), [])
        self.assertNotIn("bulk_archive", self.options(response))
        soup = self.make_soup(response.content.decode())
        self.assertIsNone(
            soup.select_one("#search_preferences [type='radio'][name='archived']")
        )

    def test_should_label_archived_with_archive_action_hidden(self):
        self.setup_mixed()
        profile = self.get_or_create_test_user().profile
        profile.display_archive_bookmark_action = False
        profile.save()

        response = self.client.get(self.url + "?archived=include")

        self.assertEqual(self.labelled_titles(response), ["foo archived"])

    def test_should_include_tags_of_archived_matches(self):
        self.setup_mixed()

        response = self.client.get(self.url + "?q=foo&archived=include")

        soup = self.make_soup(response.content.decode())
        tag_cloud = soup.select_one("div.tag-cloud").text
        self.assertIn("archived-tag", tag_cloud)
        self.assertIn("active-tag", tag_cloud)

    def test_should_page_over_one_sorted_list(self):
        profile = self.get_or_create_test_user().profile
        profile.items_per_page = 10
        profile.save()
        for i in range(15):
            self.setup_bookmark(title=f"foo {i:02}", is_archived=i % 2 == 1)

        url = self.url + "?q=foo&sort=title_asc&archived=include"
        first = self.client.get(url)
        second = self.client.get(url + "&page=2")

        self.assertEqual(self.titles(first), [f"foo {i:02}" for i in range(10)])
        self.assertEqual(self.titles(second), [f"foo {i:02}" for i in range(10, 15)])
        self.assertContains(first, 'data-bookmarks-total="15"')
        self.assertContains(first, "archived=include&amp;page=2")

    def test_should_offer_and_run_unarchive(self):
        _, archived, other = self.setup_mixed()
        action_url = reverse("linkding:bookmarks.index.action") + "?archived=include"

        response = self.client.get(self.url + "?archived=include")
        self.assertContains(response, 'name="unarchive"')
        self.client.post(action_url, {"unarchive": archived.id})

        archived.refresh_from_db()
        self.assertFalse(archived.is_archived)
        response = self.client.post(action_url, {"unarchive": other[1].id})
        self.assertEqual(response.status_code, 404)
        self.assertTrue(Bookmark.objects.get(id=other[1].id).is_archived)

    def test_bulk_select_across_should_include_archived(self):
        active, archived, other = self.setup_mixed()
        unmatched = self.setup_bookmark(title="bar", is_archived=True)
        action_url = (
            reverse("linkding:bookmarks.index.action") + "?q=foo&archived=include"
        )

        response = self.client.get(self.url + "?q=foo&archived=include")
        self.assertIn("bulk_archive", self.options(response))
        self.assertIn("bulk_unarchive", self.options(response))

        for bulk_action, expected in [
            ("bulk_archive", True),
            ("bulk_unarchive", False),
        ]:
            self.client.post(
                action_url,
                {
                    "bulk_action": bulk_action,
                    "bulk_execute": "",
                    "bulk_select_across": "on",
                },
            )
            for bookmark in [active, archived]:
                bookmark.refresh_from_db()
                self.assertEqual(bookmark.is_archived, expected)
            unmatched.refresh_from_db()
            self.assertTrue(unmatched.is_archived)
            self.assertFalse(Bookmark.objects.get(id=other[0].id).is_archived)
            self.assertTrue(Bookmark.objects.get(id=other[1].id).is_archived)

    def test_preferences_should_apply_and_keep_but_not_save_archived(self):
        response = self.client.post(self.url, {"apply": "", "archived": "include"})
        self.assertRedirects(response, self.url + "?archived=include")

        response = self.client.post(self.url, {"apply": "", "archived": "off"})
        self.assertRedirects(response, self.url)

        response = self.client.get(self.url + "?archived=include")
        soup = self.make_soup(response.content.decode())
        self.assertIsNotNone(
            soup.select_one(
                "#search input[type='hidden'][name='archived'][value='include']"
            )
        )
        checked = soup.select_one("#search_preferences input[name='archived'][checked]")
        self.assertEqual(checked["value"], "include")

        self.client.post(self.url, {"save": "", "archived": "include"})
        profile = self.get_or_create_test_user().profile
        profile.refresh_from_db()
        self.assertNotIn("archived", profile.search_preferences)


class SearchIncludeArchivedApiTestCase(LinkdingApiTestCase, BookmarkFactoryMixin):
    def setUp(self) -> None:
        self.url = reverse("linkding:bookmark-list")

    def ids(self, query):
        response = self.get(self.url + query)
        self.assertEqual(response.data["count"], len(response.data["results"]))
        return sorted(item["id"] for item in response.data["results"])

    def test_should_refuse_anonymous(self):
        self.setup_bookmark(is_archived=True, shared=True)

        self.get(self.url + "?archived=include", expected_status_code=401)

    def test_should_include_archived_only_when_requested(self):
        self.authenticate()
        tag = self.setup_tag(name="news")
        active = self.setup_bookmark(title="foo a", tags=[tag], unread=True)
        archived = self.setup_bookmark(title="foo b", is_archived=True, tags=[tag])
        plain = self.setup_bookmark(title="bar", is_archived=True)
        other_user = self.setup_user()
        self.setup_bookmark(title="foo", user=other_user)
        self.setup_bookmark(title="foo", user=other_user, is_archived=True)
        both = sorted([active.id, archived.id])

        self.assertEqual(
            self.ids("?archived=include"), sorted([active.id, archived.id, plain.id])
        )
        self.assertEqual(self.ids("?archived=include&q=foo"), both)
        self.assertEqual(self.ids("?archived=include&q=%23news"), both)
        self.assertEqual(self.ids("?archived=include&q=foo and not bar"), both)
        self.assertEqual(self.ids("?archived=include&unread=yes"), [active.id])
        self.assertEqual(
            self.ids("?archived=include&unread=no"), sorted([archived.id, plain.id])
        )
        for value in OTHER_VALUES[1:]:
            self.assertEqual(self.ids(f"?archived={value}"), [active.id])
        self.assertEqual(self.ids(""), [active.id])

        response = self.get(
            self.url + "?archived=include&sort=title_asc&limit=2&offset=1"
        )
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(
            [item["id"] for item in response.data["results"]], [active.id, archived.id]
        )
        self.assertEqual(
            [item["is_archived"] for item in response.data["results"]], [False, True]
        )

        response = self.get(reverse("linkding:bookmark-archived") + "?archived=include")
        self.assertCountEqual(
            [item["id"] for item in response.data["results"]], [archived.id, plain.id]
        )
