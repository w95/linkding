from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

from bookmarks.models import build_tag_string
from bookmarks.tests.helpers import BookmarkFactoryMixin


class BookmarkEditViewTestCase(TestCase, BookmarkFactoryMixin):
    def setUp(self) -> None:
        user = self.get_or_create_test_user()
        self.client.force_login(user)

    def create_form_data(self, overrides=None):
        if overrides is None:
            overrides = {}
        form_data = {
            "url": "http://example.com/edited",
            "tag_string": "editedtag1 editedtag2",
            "title": "edited title",
            "description": "edited description",
            "notes": "edited notes",
            "unread": False,
            "shared": False,
        }
        return {**form_data, **overrides}

    def test_should_render_successfully(self):
        bookmark = self.setup_bookmark()
        response = self.client.get(
            reverse("linkding:bookmarks.edit", args=[bookmark.id])
        )
        self.assertEqual(response.status_code, 200)

    def test_should_edit_bookmark(self):
        bookmark = self.setup_bookmark()
        form_data = self.create_form_data({"id": bookmark.id})

        self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )

        bookmark.refresh_from_db()

        self.assertEqual(bookmark.owner, self.user)
        self.assertEqual(bookmark.url, form_data["url"])
        self.assertEqual(bookmark.title, form_data["title"])
        self.assertEqual(bookmark.description, form_data["description"])
        self.assertEqual(bookmark.notes, form_data["notes"])
        self.assertEqual(bookmark.unread, form_data["unread"])
        self.assertEqual(bookmark.shared, form_data["shared"])
        self.assertEqual(bookmark.tags.count(), 2)
        tags = bookmark.tags.order_by("name").all()
        self.assertEqual(tags[0].name, "editedtag1")
        self.assertEqual(tags[1].name, "editedtag2")

    def test_should_return_422_with_invalid_form(self):
        bookmark = self.setup_bookmark()
        form_data = self.create_form_data({"id": bookmark.id, "url": ""})
        response = self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )
        self.assertEqual(response.status_code, 422)

    def test_should_edit_unread_state(self):
        bookmark = self.setup_bookmark()

        form_data = self.create_form_data({"id": bookmark.id, "unread": True})
        self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )
        bookmark.refresh_from_db()
        self.assertTrue(bookmark.unread)

        form_data = self.create_form_data({"id": bookmark.id, "unread": False})
        self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )
        bookmark.refresh_from_db()
        self.assertFalse(bookmark.unread)

    def test_should_edit_shared_state(self):
        bookmark = self.setup_bookmark()

        form_data = self.create_form_data({"id": bookmark.id, "shared": True})
        self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )
        bookmark.refresh_from_db()
        self.assertTrue(bookmark.shared)

        form_data = self.create_form_data({"id": bookmark.id, "shared": False})
        self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )
        bookmark.refresh_from_db()
        self.assertFalse(bookmark.shared)

    def test_should_prefill_bookmark_form_fields(self):
        tag1 = self.setup_tag()
        tag2 = self.setup_tag()
        bookmark = self.setup_bookmark(
            tags=[tag1, tag2],
            title="edited title",
            description="edited description",
            notes="edited notes",
        )

        response = self.client.get(
            reverse("linkding:bookmarks.edit", args=[bookmark.id])
        )
        html = response.content.decode()

        self.assertInHTML(
            f"""
            <input type="text" name="url" aria-invalid="false" autocomplete="off" autofocus class="form-input" required id="id_url" value="{bookmark.url}">
            """,
            html,
        )

        tag_string = build_tag_string(bookmark.tag_names, " ")
        self.assertInHTML(
            f"""
                <ld-tag-autocomplete input-id="id_tag_string" input-name="tag_string" input-value="{tag_string}"
                         input-aria-describedby="id_tag_string_help">
                </ld-tag-autocomplete>
        """,
            html,
        )

        self.assertInHTML(
            f"""
            <input type="text" name="title" value="{bookmark.title}" maxlength="512" autocomplete="off" 
                    class="form-input" id="id_title">
        """,
            html,
        )

        self.assertInHTML(
            f"""
            <textarea name="description" cols="40" rows="3" class="form-input" id="id_description">
                {bookmark.description}
            </textarea>
        """,
            html,
        )

        self.assertInHTML(
            f"""
            <textarea name="notes" cols="40" rows="8" class="form-input" id="id_notes" aria-describedby="id_notes_help">
                {bookmark.notes}
            </textarea>
        """,
            html,
        )

    def test_should_prevent_duplicate_urls(self):
        edited_bookmark = self.setup_bookmark(url="http://example.com/edited")
        existing_bookmark = self.setup_bookmark(url="http://example.com/existing")
        other_user_bookmark = self.setup_bookmark(
            url="http://example.com/other-user", user=User.objects.create_user("other")
        )

        # if the URL isn't modified it's not a duplicate
        form_data = self.create_form_data({"url": edited_bookmark.url})
        response = self.client.post(
            reverse("linkding:bookmarks.edit", args=[edited_bookmark.id]), form_data
        )
        self.assertEqual(response.status_code, 302)

        # if the URL is already bookmarked by another user, it's not a duplicate
        form_data = self.create_form_data({"url": other_user_bookmark.url})
        response = self.client.post(
            reverse("linkding:bookmarks.edit", args=[edited_bookmark.id]), form_data
        )
        self.assertEqual(response.status_code, 302)

        # if the URL is already bookmarked by the same user, it's a duplicate
        form_data = self.create_form_data({"url": existing_bookmark.url})
        response = self.client.post(
            reverse("linkding:bookmarks.edit", args=[edited_bookmark.id]), form_data
        )
        self.assertEqual(response.status_code, 422)
        self.assertInHTML(
            "<li>A bookmark with this URL already exists.</li>",
            response.content.decode(),
        )
        edited_bookmark.refresh_from_db()
        self.assertNotEqual(edited_bookmark.url, existing_bookmark.url)

    def test_should_prevent_duplicate_normalized_urls(self):
        self.setup_bookmark(url="https://EXAMPLE.COM/path/?z=1&a=2")

        edited_bookmark = self.setup_bookmark(url="http://different.com")

        form_data = self.create_form_data({"url": "https://example.com/path?a=2&z=1"})
        response = self.client.post(
            reverse("linkding:bookmarks.edit", args=[edited_bookmark.id]), form_data
        )

        self.assertEqual(response.status_code, 422)
        self.assertInHTML(
            "<li>A bookmark with this URL already exists.</li>",
            response.content.decode(),
        )

        edited_bookmark.refresh_from_db()
        self.assertEqual(edited_bookmark.url, "http://different.com")

    def test_should_redirect_to_return_url(self):
        bookmark = self.setup_bookmark()
        form_data = self.create_form_data()

        url = (
            reverse("linkding:bookmarks.edit", args=[bookmark.id])
            + "?return_url="
            + reverse("linkding:bookmarks.close")
        )
        response = self.client.post(url, form_data)

        self.assertRedirects(response, reverse("linkding:bookmarks.close"))

    def test_should_redirect_to_bookmark_index_by_default(self):
        bookmark = self.setup_bookmark()
        form_data = self.create_form_data()

        response = self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )

        self.assertRedirects(response, reverse("linkding:bookmarks.index"))

    def test_should_not_redirect_to_external_url(self):
        bookmark = self.setup_bookmark()

        def post_with(return_url, follow=None):
            form_data = self.create_form_data()
            url = (
                reverse("linkding:bookmarks.edit", args=[bookmark.id])
                + f"?return_url={return_url}"
            )
            return self.client.post(url, form_data, follow=follow)

        response = post_with("https://example.com")
        self.assertRedirects(response, reverse("linkding:bookmarks.index"))
        response = post_with("//example.com")
        self.assertRedirects(response, reverse("linkding:bookmarks.index"))
        response = post_with("://example.com")
        self.assertRedirects(response, reverse("linkding:bookmarks.index"))

        response = post_with("/foo//example.com", follow=True)
        self.assertEqual(response.status_code, 404)

    def test_can_only_edit_own_bookmarks(self):
        other_user = User.objects.create_user(
            "otheruser", "otheruser@example.com", "password123"
        )
        bookmark = self.setup_bookmark(user=other_user)
        form_data = self.create_form_data({"id": bookmark.id})

        response = self.client.post(
            reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
        )
        bookmark.refresh_from_db()
        self.assertNotEqual(bookmark.url, form_data["url"])
        self.assertEqual(response.status_code, 404)

    def test_should_respect_share_profile_setting(self):
        bookmark = self.setup_bookmark()

        self.user.profile.enable_sharing = False
        self.user.profile.save()
        response = self.client.get(
            reverse("linkding:bookmarks.edit", args=[bookmark.id])
        )
        html = response.content.decode()

        self.assertInHTML(
            """
            <div class="form-checkbox">
                <input type="checkbox" name="shared" aria-describedby="id_shared_help" id="id_shared">
                <i class="form-icon"></i>
                <label for="id_shared">Share</label>
            </div>
            """,
            html,
            count=0,
        )

        self.user.profile.enable_sharing = True
        self.user.profile.save()
        response = self.client.get(
            reverse("linkding:bookmarks.edit", args=[bookmark.id])
        )
        html = response.content.decode()

        self.assertInHTML(
            """
            <div class="form-checkbox">
                <input type="checkbox" name="shared" aria-describedby="id_shared_help" id="id_shared">
                <i class="form-icon"></i>
                <label for="id_shared">Share</label>
            </div>
            """,
            html,
            count=1,
        )

    def test_should_hide_notes_if_there_are_no_notes(self):
        bookmark = self.setup_bookmark()
        response = self.client.get(
            reverse("linkding:bookmarks.edit", args=[bookmark.id])
        )

        self.assertContains(response, '<details class="notes">', count=1)

    def test_should_show_notes_if_there_are_notes(self):
        bookmark = self.setup_bookmark(notes="test notes")
        response = self.client.get(
            reverse("linkding:bookmarks.edit", args=[bookmark.id])
        )

        self.assertContains(response, '<details class="notes" open>', count=1)

    archive_actions = [
        ("archive", "Save and archive", True),
        ("unarchive", "Save and unarchive", False),
    ]

    def assertArchiveButton(self, html, is_archived):
        archive = (
            '<input type="submit" name="archive" value="Save and archive" class="btn">'
        )
        unarchive = '<input type="submit" name="unarchive" value="Save and unarchive" class="btn">'
        self.assertInHTML(archive, html, count=0 if is_archived else 1)
        self.assertInHTML(unarchive, html, count=1 if is_archived else 0)

    def test_should_show_matching_archive_button_after_save(self):
        for is_archived in [False, True]:
            bookmark = self.setup_bookmark(is_archived=is_archived)
            response = self.client.get(
                reverse("linkding:bookmarks.edit", args=[bookmark.id])
            )
            html = response.content.decode()

            self.assertArchiveButton(html, is_archived)
            # Save must stay the first submit button, it is used when pressing Enter
            first_submit = html.index('type="submit"', html.index("bookmarks-form"))
            save = html.index('value="Save"')
            self.assertLess(first_submit, save)
            self.assertLess(save, html.index('value="Save and '))
            self.assertEqual(html[first_submit:save].count("<input"), 0)

    def test_should_not_show_archive_buttons_on_new_page(self):
        existing = self.setup_bookmark(is_archived=True)
        url = reverse("linkding:bookmarks.new")

        for response in [
            self.client.get(url),
            self.client.get(url + f"?url={existing.url}"),
            self.client.post(url, self.create_form_data({"url": ""})),
        ]:
            html = response.content.decode()
            self.assertNotIn("Save and archive", html)
            self.assertNotIn("Save and unarchive", html)

    def test_should_save_edits_and_set_archive_state(self):
        for name, value, expected in self.archive_actions:
            for was_archived in [False, True]:
                with self.subTest(name=name, was_archived=was_archived):
                    bookmark = self.setup_bookmark(is_archived=was_archived)
                    form_data = self.create_form_data(
                        {
                            "url": f"http://example.com/{bookmark.id}",
                            "unread": True,
                            "shared": True,
                            name: value,
                        }
                    )

                    response = self.client.post(
                        reverse("linkding:bookmarks.edit", args=[bookmark.id]),
                        form_data,
                    )

                    self.assertRedirects(response, reverse("linkding:bookmarks.index"))
                    bookmark.refresh_from_db()
                    self.assertEqual(bookmark.is_archived, expected)
                    for field in ["url", "title", "description", "notes"]:
                        self.assertEqual(getattr(bookmark, field), form_data[field])
                    self.assertTrue(bookmark.unread)
                    self.assertTrue(bookmark.shared)
                    self.assertEqual(
                        sorted(bookmark.tag_names), ["editedtag1", "editedtag2"]
                    )

    def test_should_keep_archive_state_on_plain_save(self):
        for is_archived in [False, True]:
            bookmark = self.setup_bookmark(is_archived=is_archived)
            form_data = self.create_form_data(
                {"url": f"http://example.com/{bookmark.id}"}
            )

            self.client.post(
                reverse("linkding:bookmarks.edit", args=[bookmark.id]), form_data
            )

            bookmark.refresh_from_db()
            self.assertEqual(bookmark.title, form_data["title"])
            self.assertEqual(bookmark.is_archived, is_archived)

    def test_should_redirect_to_safe_return_url_after_archive_actions(self):
        index = reverse("linkding:bookmarks.index")
        archived = reverse("linkding:bookmarks.archived")

        for name, value, _ in self.archive_actions:
            bookmark = self.setup_bookmark()
            url = reverse("linkding:bookmarks.edit", args=[bookmark.id])
            form_data = self.create_form_data(
                {"url": f"http://example.com/{bookmark.id}", name: value}
            )
            for query, expected in [
                (f"?return_url={archived}", archived),
                ("", index),
                ("?return_url=https://example.com", index),
                ("?return_url=//example.com", index),
            ]:
                with self.subTest(name=name, query=query):
                    response = self.client.post(url + query, form_data)
                    self.assertRedirects(response, expected)

    def test_should_not_change_anything_with_invalid_form(self):
        other = self.setup_bookmark(url="http://example.com/existing")

        for name, value, target in self.archive_actions:
            for url in ["", "not a url", other.url]:
                with self.subTest(name=name, url=url):
                    bookmark = self.setup_bookmark(is_archived=not target)
                    form_data = self.create_form_data({"url": url, name: value})

                    response = self.client.post(
                        reverse("linkding:bookmarks.edit", args=[bookmark.id]),
                        form_data,
                    )

                    self.assertEqual(response.status_code, 422)
                    self.assertArchiveButton(response.content.decode(), not target)
                    original_url, original_title = bookmark.url, bookmark.title
                    bookmark.refresh_from_db()
                    self.assertEqual(bookmark.url, original_url)
                    self.assertEqual(bookmark.title, original_title)
                    self.assertEqual(bookmark.is_archived, not target)

    def test_should_not_allow_archive_actions_without_permission(self):
        other_user = User.objects.create_user("otheruser")

        for signed_in in [True, False]:
            if not signed_in:
                self.client.logout()
            for name, value, target in self.archive_actions:
                with self.subTest(name=name, signed_in=signed_in):
                    owner = other_user if signed_in else self.user
                    bookmark = self.setup_bookmark(user=owner, is_archived=not target)
                    url = reverse("linkding:bookmarks.edit", args=[bookmark.id])

                    response = self.client.post(
                        url, self.create_form_data({name: value})
                    )

                    if signed_in:
                        self.assertEqual(response.status_code, 404)
                    else:
                        self.assertRedirects(
                            response,
                            f"/login?next={url}",
                            fetch_redirect_response=False,
                        )
                    original_url = bookmark.url
                    bookmark.refresh_from_db()
                    self.assertEqual(bookmark.url, original_url)
                    self.assertEqual(bookmark.is_archived, not target)
