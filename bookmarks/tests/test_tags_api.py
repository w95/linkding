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
