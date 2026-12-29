from urllib.parse import urlencode

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework import status

from bookmarks.models import Bookmark, Tag
from bookmarks.tests.helpers import BookmarkFactoryMixin, LinkdingApiTestCase


class TagsApiTestCase(LinkdingApiTestCase, BookmarkFactoryMixin):
    def test_delete_tag(self):
        self.authenticate()

        tag = self.setup_tag()

        url = reverse("linkding:tag-detail", kwargs={"pk": tag.id})
        self.delete(url, expected_status_code=status.HTTP_204_NO_CONTENT)

        self.assertFalse(Tag.objects.filter(id=tag.id).exists())

    def test_delete_tag_keeps_tagged_bookmarks(self):
        self.authenticate()

        tag = self.setup_tag()
        bookmark = self.setup_bookmark(tags=[tag])

        url = reverse("linkding:tag-detail", kwargs={"pk": tag.id})
        self.delete(url, expected_status_code=status.HTTP_204_NO_CONTENT)

        self.assertFalse(Tag.objects.filter(id=tag.id).exists())
        self.assertTrue(Bookmark.objects.filter(id=bookmark.id).exists())
        self.assertEqual(bookmark.tags.count(), 0)

    def test_can_not_delete_tag_of_other_user(self):
        self.authenticate()

        other_user = self.setup_user()
        tag = self.setup_tag(user=other_user)

        url = reverse("linkding:tag-detail", kwargs={"pk": tag.id})
        self.delete(url, expected_status_code=status.HTTP_404_NOT_FOUND)

        self.assertTrue(Tag.objects.filter(id=tag.id).exists())

    def rename_tag(self, tag, name, expected_status_code=status.HTTP_200_OK):
        url = reverse("linkding:tag-detail", kwargs={"pk": tag.id})
        return self.patch(
            url, {"name": name}, expected_status_code=expected_status_code
        )

    def assertTagName(self, tag, name):
        tag.refresh_from_db()
        self.assertEqual(tag.name, name)

    def test_rename_tag(self):
        self.authenticate()
        tag = self.setup_tag(name="old-name")
        date_added = tag.date_added
        bookmark = self.setup_bookmark(tags=[tag])

        response = self.rename_tag(tag, "new-name")

        self.assertEqual(response.data["id"], tag.id)
        self.assertEqual(response.data["name"], "new-name")
        self.assertTagName(tag, "new-name")
        self.assertEqual(tag.date_added, date_added)
        self.assertEqual(list(bookmark.tags.all()), [tag])

    def test_rename_tag_with_put(self):
        self.authenticate()
        tag = self.setup_tag(name="old-name")

        url = reverse("linkding:tag-detail", kwargs={"pk": tag.id})
        self.put(url, {"name": "new-name"}, expected_status_code=status.HTTP_200_OK)

        self.assertTagName(tag, "new-name")

    def test_rename_tag_change_capitalization(self):
        self.authenticate()
        tag = self.setup_tag(name="name")

        self.rename_tag(tag, "Name")

        self.assertTagName(tag, "Name")

    def test_rename_tag_sanitizes_spaces(self):
        self.authenticate()
        tag = self.setup_tag()

        self.rename_tag(tag, "  new tag name  ")

        self.assertTagName(tag, "new-tag-name")

    def test_can_not_rename_tag_to_existing_name(self):
        self.authenticate()
        self.setup_tag(name="existing-name")
        tag = self.setup_tag(name="old-name")

        response = self.rename_tag(
            tag, "Existing Name", expected_status_code=status.HTTP_400_BAD_REQUEST
        )

        self.assertIn("name", response.data)
        self.assertTagName(tag, "old-name")

    def test_can_not_rename_tag_to_invalid_name(self):
        self.authenticate()
        tag = self.setup_tag(name="old-name")

        for name in ["", "   ", "a" * 65]:
            with self.subTest(name=name):
                response = self.rename_tag(
                    tag, name, expected_status_code=status.HTTP_400_BAD_REQUEST
                )

                self.assertIn("name", response.data)
                self.assertTagName(tag, "old-name")

    def test_can_not_rename_tag_of_other_user(self):
        self.authenticate()
        other_user = self.setup_user()
        tag = self.setup_tag(user=other_user, name="old-name")

        self.rename_tag(tag, "new-name", expected_status_code=status.HTTP_404_NOT_FOUND)

        self.assertTagName(tag, "old-name")

    def test_rename_tag_to_name_used_by_other_user(self):
        self.authenticate()
        other_user = self.setup_user()
        self.setup_tag(user=other_user, name="new-name")
        tag = self.setup_tag(name="old-name")

        self.rename_tag(tag, "new-name")

        self.assertTagName(tag, "new-name")

    def test_list_tags_includes_bookmark_count(self):
        self.authenticate()
        unused_tag = self.setup_tag()
        used_tag = self.setup_tag()
        self.setup_bookmark(tags=[used_tag])
        self.setup_bookmark(tags=[used_tag], is_archived=True)

        response = self.get(
            reverse("linkding:tag-list"), expected_status_code=status.HTTP_200_OK
        )

        counts = {tag["id"]: tag["bookmark_count"] for tag in response.data["results"]}
        self.assertEqual(counts, {unused_tag.id: 0, used_tag.id: 2})

    def test_list_tags_pagination_keeps_order(self):
        self.authenticate()
        tags = [self.setup_tag(name=name) for name in ["c", "a", "d", "b"]]
        # give later tags fewer bookmarks, so that order does not follow counts
        self.setup_bookmark(tags=tags[:3])
        self.setup_bookmark(tags=tags[:1])

        url = reverse("linkding:tag-list")
        ids = []
        for offset in [0, 2]:
            response = self.get(
                f"{url}?limit=2&offset={offset}",
                expected_status_code=status.HTTP_200_OK,
            )
            ids += [tag["id"] for tag in response.data["results"]]

        self.assertEqual(ids, [tag.id for tag in tags])

    def test_list_tags_query_count_does_not_grow_with_tags(self):
        self.authenticate()
        url = reverse("linkding:tag-list")

        def count_queries():
            with CaptureQueriesContext(connection) as context:
                self.get(url, expected_status_code=status.HTTP_200_OK)
            return len(context.captured_queries)

        self.setup_bookmark(tags=[self.setup_tag()])
        # warm up, the first request may run additional queries
        count_queries()
        expected_count = count_queries()

        for _ in range(5):
            self.setup_bookmark(tags=[self.setup_tag()])
            self.setup_tag()

        self.assertEqual(count_queries(), expected_count)

    def test_retrieve_tag_includes_bookmark_count(self):
        self.authenticate()
        tag = self.setup_tag()
        self.setup_bookmark(tags=[tag])
        self.setup_bookmark(tags=[tag], is_archived=True)

        url = reverse("linkding:tag-detail", kwargs={"pk": tag.id})
        response = self.get(url, expected_status_code=status.HTTP_200_OK)

        self.assertEqual(response.data["bookmark_count"], 2)

    def test_create_tag_includes_bookmark_count(self):
        self.authenticate()

        response = self.post(
            reverse("linkding:tag-list"),
            {"name": "new-tag"},
            expected_status_code=status.HTTP_201_CREATED,
        )

        self.assertEqual(response.data["bookmark_count"], 0)

    def test_create_existing_tag_returns_bookmark_count(self):
        self.authenticate()
        tag = self.setup_tag(name="existing-tag")
        self.setup_bookmark(tags=[tag])
        self.setup_bookmark(tags=[tag], is_archived=True)

        response = self.post(
            reverse("linkding:tag-list"),
            {"name": "Existing-Tag"},
            expected_status_code=status.HTTP_201_CREATED,
        )

        self.assertEqual(response.data["id"], tag.id)
        self.assertEqual(response.data["bookmark_count"], 2)

    def search_tags(self, search):
        url = reverse("linkding:tag-list")
        response = self.get(
            f"{url}?{urlencode({'search': search})}",
            expected_status_code=status.HTTP_200_OK,
        )
        return [tag["name"] for tag in response.data["results"]]

    def test_search_tags_by_part_of_name(self):
        self.authenticate()
        self.setup_tag(name="webdevelopment")
        self.setup_tag(name="music")

        self.assertEqual(self.search_tags("dev"), ["webdevelopment"])
        self.assertEqual(self.search_tags("  dev  "), ["webdevelopment"])

    def test_search_tags_ignores_case(self):
        self.authenticate()
        self.setup_tag(name="DevOps")
        self.setup_tag(name="webdev")

        for search in ["dev", "DEV", "dEv"]:
            with self.subTest(search=search):
                self.assertEqual(self.search_tags(search), ["DevOps", "webdev"])

    def test_search_tags_without_match(self):
        self.authenticate()
        self.setup_tag(name="music")

        self.assertEqual(self.search_tags("dev"), [])

    def test_search_tags_with_empty_value_returns_all_tags(self):
        self.authenticate()
        self.setup_tag(name="dev")
        self.setup_tag(name="music")

        for search in ["", "   "]:
            with self.subTest(search=search):
                self.assertEqual(self.search_tags(search), ["dev", "music"])

    def test_search_tags_excludes_tags_of_other_user(self):
        self.authenticate()
        other_user = self.setup_user()
        self.setup_tag(name="dev")
        self.setup_tag(user=other_user, name="devops")

        self.assertEqual(self.search_tags("dev"), ["dev"])

    def test_search_tags_includes_bookmark_count(self):
        self.authenticate()
        tag = self.setup_tag(name="dev")
        other_tag = self.setup_tag(name="music")
        self.setup_bookmark(tags=[tag, other_tag])
        self.setup_bookmark(tags=[tag], is_archived=True)

        url = reverse("linkding:tag-list")
        response = self.get(
            f"{url}?search=dev", expected_status_code=status.HTTP_200_OK
        )

        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["bookmark_count"], 2)

    def test_retrieve_tag_ignores_search(self):
        self.authenticate()
        tag = self.setup_tag(name="music")

        url = reverse("linkding:tag-detail", kwargs={"pk": tag.id})
        response = self.get(
            f"{url}?search=dev", expected_status_code=status.HTTP_200_OK
        )

        self.assertEqual(response.data["id"], tag.id)
