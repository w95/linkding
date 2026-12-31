import datetime
import email
import unittest
import urllib.parse
from xml.etree import ElementTree

from django.conf import settings
from django.test import TestCase
from django.urls import reverse

from bookmarks.feeds import sanitize
from bookmarks.models import FeedToken, User
from bookmarks.tests.helpers import BookmarkFactoryMixin


def rfc2822_date(date):
    if not isinstance(date, datetime.datetime):
        date = datetime.datetime.combine(date, datetime.time())
    return email.utils.format_datetime(date)


class FeedsTestCase(TestCase, BookmarkFactoryMixin):
    def setUp(self) -> None:
        user = self.get_or_create_test_user()
        self.client.force_login(user)
        self.token = FeedToken.objects.get_or_create(user=user)[0]

    def assertFeedItems(self, response, bookmarks):
        self.assertContains(response, "<item>", count=len(bookmarks))

        for bookmark in bookmarks:
            categories = []
            for tag in bookmark.tag_names:
                categories.append(f"<category>{tag}</category>")

            if bookmark.resolved_description:
                expected_description = (
                    f"<description>{bookmark.resolved_description}</description>"
                )
            else:
                expected_description = "<description/>"

            expected_item = (
                "<item>"
                f"<title>{bookmark.resolved_title}</title>"
                f"<link>{bookmark.url}</link>"
                f"{expected_description}"
                f"<pubDate>{rfc2822_date(bookmark.date_added)}</pubDate>"
                f"<guid>{bookmark.url}</guid>"
                f"{''.join(categories)}"
                "</item>"
            )
            self.assertContains(response, expected_item, count=1)

    def test_all_returns_404_for_unknown_feed_token(self):
        response = self.client.get(reverse("linkding:feeds.all", args=["foo"]))

        self.assertEqual(response.status_code, 404)

    def test_all_metadata(self):
        feed_url = reverse("linkding:feeds.all", args=[self.token.key])
        response = self.client.get(feed_url)
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "<title>All bookmarks</title>")
        self.assertContains(response, "<description>All bookmarks</description>")
        self.assertContains(response, f"<link>http://testserver{feed_url}</link>")
        self.assertContains(
            response, f'<atom:link href="http://testserver{feed_url}" rel="self"/>'
        )

    def test_all_returns_all_unarchived_bookmarks(self):
        bookmarks = [
            self.setup_bookmark(description="test description"),
            self.setup_bookmark(description=""),
            self.setup_bookmark(unread=True, description="test description"),
        ]
        self.setup_bookmark(is_archived=True)
        self.setup_bookmark(is_archived=True)
        self.setup_bookmark(is_archived=True)

        response = self.client.get(reverse("linkding:feeds.all", args=[self.token.key]))
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, bookmarks)

    def test_all_returns_only_user_owned_bookmarks(self):
        other_user = User.objects.create_user(
            "otheruser", "otheruser@example.com", "password123"
        )
        self.setup_bookmark(unread=True, user=other_user)
        self.setup_bookmark(unread=True, user=other_user)
        self.setup_bookmark(unread=True, user=other_user)

        response = self.client.get(reverse("linkding:feeds.all", args=[self.token.key]))
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "<item>", count=0)

    def test_unread_returns_404_for_unknown_feed_token(self):
        response = self.client.get(reverse("linkding:feeds.unread", args=["foo"]))

        self.assertEqual(response.status_code, 404)

    def test_unread_metadata(self):
        feed_url = reverse("linkding:feeds.unread", args=[self.token.key])
        response = self.client.get(feed_url)
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "<title>Unread bookmarks</title>")
        self.assertContains(response, "<description>All unread bookmarks</description>")
        self.assertContains(response, f"<link>http://testserver{feed_url}</link>")
        self.assertContains(
            response, f'<atom:link href="http://testserver{feed_url}" rel="self"/>'
        )

    def test_unread_returns_unread_and_unarchived_bookmarks(self):
        self.setup_bookmark(unread=False)
        self.setup_bookmark(unread=False)
        self.setup_bookmark(unread=False)
        self.setup_bookmark(unread=True, is_archived=True)
        self.setup_bookmark(unread=True, is_archived=True)
        self.setup_bookmark(unread=False, is_archived=True)

        unread_bookmarks = [
            self.setup_bookmark(unread=True, description="test description"),
            self.setup_bookmark(unread=True, description=""),
            self.setup_bookmark(unread=True, description="test description"),
        ]

        response = self.client.get(
            reverse("linkding:feeds.unread", args=[self.token.key])
        )
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, unread_bookmarks)

    def test_unread_returns_only_user_owned_bookmarks(self):
        other_user = User.objects.create_user(
            "otheruser", "otheruser@example.com", "password123"
        )
        self.setup_bookmark(unread=True, user=other_user)
        self.setup_bookmark(unread=True, user=other_user)
        self.setup_bookmark(unread=True, user=other_user)

        response = self.client.get(
            reverse("linkding:feeds.unread", args=[self.token.key])
        )
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "<item>", count=0)

    def test_shared_returns_404_for_unknown_feed_token(self):
        response = self.client.get(reverse("linkding:feeds.shared", args=["foo"]))

        self.assertEqual(response.status_code, 404)

    def test_shared_metadata(self):
        feed_url = reverse("linkding:feeds.shared", args=[self.token.key])
        response = self.client.get(feed_url)
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "<title>Shared bookmarks</title>")
        self.assertContains(response, "<description>All shared bookmarks</description>")
        self.assertContains(response, f"<link>http://testserver{feed_url}</link>")
        self.assertContains(
            response, f'<atom:link href="http://testserver{feed_url}" rel="self"/>'
        )

    def test_shared_returns_shared_bookmarks_only(self):
        user1 = self.setup_user(enable_sharing=True)
        user2 = self.setup_user(enable_sharing=False)

        self.setup_bookmark()
        self.setup_bookmark(shared=False, user=user1)
        self.setup_bookmark(shared=True, user=user2)

        shared_bookmarks = [
            self.setup_bookmark(shared=True, user=user1, description="test"),
            self.setup_bookmark(shared=True, user=user1, description="test"),
            self.setup_bookmark(shared=True, user=user1, description="test"),
        ]

        response = self.client.get(
            reverse("linkding:feeds.shared", args=[self.token.key])
        )
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, shared_bookmarks)

    def test_shared_user_parameter(self):
        user1 = self.setup_user(enable_sharing=True)
        user2 = self.setup_user(enable_sharing=True)

        user1_bookmarks = [
            self.setup_bookmark(shared=True, user=user1),
            self.setup_bookmark(shared=True, user=user1),
        ]
        user2_bookmarks = [self.setup_bookmark(shared=True, user=user2)]

        feed_url = reverse("linkding:feeds.shared", args=[self.token.key])

        # without user parameter
        response = self.client.get(feed_url)
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, user1_bookmarks + user2_bookmarks)

        # with user parameter
        response = self.client.get(feed_url + f"?user={user1.username}")
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, user1_bookmarks)

        response = self.client.get(feed_url + f"?user={user2.username}")
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, user2_bookmarks)

        # with unknown user
        response = self.client.get(feed_url + "?user=unknown")
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, [])

    def test_public_shared_does_not_require_auth(self):
        response = self.client.get(reverse("linkding:feeds.public_shared"))

        self.assertEqual(response.status_code, 200)

    def test_public_shared_metadata(self):
        feed_url = reverse("linkding:feeds.public_shared")
        response = self.client.get(feed_url)
        self.assertEqual(response.status_code, 200)

        self.assertContains(response, "<title>Public shared bookmarks</title>")
        self.assertContains(
            response, "<description>All public shared bookmarks</description>"
        )
        self.assertContains(response, f"<link>http://testserver{feed_url}</link>")
        self.assertContains(
            response, f'<atom:link href="http://testserver{feed_url}" rel="self"/>'
        )

    def assertFeedTitle(self, url, title):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        channel = ElementTree.fromstring(response.content).find("channel")
        self.assertEqual(channel.findtext("title"), title)
        self.assertContains(response, f"<title>{title}</title>", count=1)

    def test_public_shared_title_names_user(self):
        user = self.setup_user(
            name="alice", enable_sharing=True, enable_public_sharing=True
        )
        user.first_name = "Alicia"
        user.last_name = "Smith"
        user.save()
        self.setup_bookmark(shared=True, user=user, title="test title")
        feed_url = reverse("linkding:feeds.public_shared")

        for params in [
            "user=alice",
            "user=alice&q=test",
            "user=alice&q=nomatch",
            "user=alice&limit=1",
            "user=alice&notes=yes",
        ]:
            with self.subTest(params=params):
                self.assertFeedTitle(
                    f"{feed_url}?{params}", "Public shared bookmarks by alice"
                )

    def test_public_shared_title_names_user_without_bookmarks(self):
        self.setup_user(name="alice", enable_sharing=True, enable_public_sharing=True)
        feed_url = reverse("linkding:feeds.public_shared")

        self.assertFeedTitle(
            f"{feed_url}?user=alice", "Public shared bookmarks by alice"
        )

    def test_public_shared_title_without_user_parameter(self):
        self.setup_user(name="alice", enable_sharing=True, enable_public_sharing=True)
        feed_url = reverse("linkding:feeds.public_shared")

        for url in [feed_url, f"{feed_url}?user="]:
            with self.subTest(url=url):
                self.assertFeedTitle(
                    f"{feed_url}?user=alice", "Public shared bookmarks by alice"
                )
                self.assertFeedTitle(url, "Public shared bookmarks")

    def test_public_shared_title_does_not_name_other_users(self):
        self.setup_user(name="alice", enable_sharing=True, enable_public_sharing=True)
        self.setup_user(name="sharing", enable_sharing=True)
        self.setup_user(name="public", enable_public_sharing=True)
        self.setup_user(name="neither")
        feed_url = reverse("linkding:feeds.public_shared")

        for username in ["unknown", "Alice", "sharing", "public", "neither"]:
            with self.subTest(username=username):
                self.assertFeedTitle(
                    f"{feed_url}?user={username}", "Public shared bookmarks"
                )

    def test_token_feed_titles_ignore_user_parameter(self):
        self.setup_user(name="alice", enable_sharing=True, enable_public_sharing=True)

        for name, title in [
            ("linkding:feeds.all", "All bookmarks"),
            ("linkding:feeds.unread", "Unread bookmarks"),
            ("linkding:feeds.shared", "Shared bookmarks"),
        ]:
            with self.subTest(name=name):
                feed_url = reverse(name, args=[self.token.key])
                self.assertFeedTitle(f"{feed_url}?user=alice", title)

    def test_public_shared_returns_publicly_shared_bookmarks_only(self):
        user1 = self.setup_user(enable_sharing=True, enable_public_sharing=True)
        user2 = self.setup_user(enable_sharing=True)
        user3 = self.setup_user(enable_sharing=False)

        self.setup_bookmark()
        self.setup_bookmark(shared=False, user=user1)
        self.setup_bookmark(shared=False, user=user2)
        self.setup_bookmark(shared=True, user=user2)
        self.setup_bookmark(shared=True, user=user3)

        public_shared_bookmarks = [
            self.setup_bookmark(shared=True, user=user1, description="test"),
            self.setup_bookmark(shared=True, user=user1, description="test"),
            self.setup_bookmark(shared=True, user=user1, description="test"),
        ]

        response = self.client.get(reverse("linkding:feeds.public_shared"))
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, public_shared_bookmarks)

    def test_public_shared_user_parameter(self):
        user1 = self.setup_user(enable_sharing=True, enable_public_sharing=True)
        user2 = self.setup_user(enable_sharing=True, enable_public_sharing=True)

        user1_bookmarks = [
            self.setup_bookmark(shared=True, user=user1),
            self.setup_bookmark(shared=True, user=user1),
        ]
        user2_bookmarks = [self.setup_bookmark(shared=True, user=user2)]

        feed_url = reverse("linkding:feeds.public_shared")

        # without user parameter
        response = self.client.get(feed_url)
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, user1_bookmarks + user2_bookmarks)

        # with user parameter
        response = self.client.get(feed_url + f"?user={user1.username}")
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, user1_bookmarks)

        response = self.client.get(feed_url + f"?user={user2.username}")
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, user2_bookmarks)

        # with unknown user
        response = self.client.get(feed_url + "?user=unknown")
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, [])

    def test_with_query(self):
        tag1 = self.setup_tag()
        bookmark1 = self.setup_bookmark()
        bookmark2 = self.setup_bookmark(tags=[tag1])
        bookmark3 = self.setup_bookmark(tags=[tag1])

        self.setup_bookmark()
        self.setup_bookmark()
        self.setup_bookmark()

        feed_url = reverse("linkding:feeds.all", args=[self.token.key])

        url = feed_url + f"?q={bookmark1.title}"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=1)
        self.assertContains(response, f"<guid>{bookmark1.url}</guid>", count=1)

        url = feed_url + "?q=" + urllib.parse.quote("#" + tag1.name)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=2)
        self.assertContains(response, f"<guid>{bookmark2.url}</guid>", count=1)
        self.assertContains(response, f"<guid>{bookmark3.url}</guid>", count=1)

        url = feed_url + "?q=" + urllib.parse.quote(f"#{tag1.name} {bookmark2.title}")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=1)
        self.assertContains(response, f"<guid>{bookmark2.url}</guid>", count=1)

    def test_unread_parameter(self):
        self.setup_bookmark(unread=True)
        self.setup_bookmark(unread=True)
        self.setup_bookmark(unread=False)
        self.setup_bookmark(unread=False)
        self.setup_bookmark(unread=False)
        self.setup_bookmark(unread=False)

        # without unread parameter
        response = self.client.get(reverse("linkding:feeds.all", args=[self.token.key]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=6)

        # with unread=yes
        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?unread=yes"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=2)

        # with unread=no
        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?unread=no"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=4)

    def test_shared_parameter(self):
        self.setup_bookmark(shared=True)
        self.setup_bookmark(shared=True)
        self.setup_bookmark(shared=False)
        self.setup_bookmark(shared=False)
        self.setup_bookmark(shared=False)
        self.setup_bookmark(shared=False)

        # without shared parameter
        response = self.client.get(reverse("linkding:feeds.all", args=[self.token.key]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=6)

        # with shared=yes
        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?shared=yes"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=2)

        # with shared=no
        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?shared=no"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=4)

    def test_with_tags(self):
        bookmarks = [
            self.setup_bookmark(description="test description"),
            self.setup_bookmark(
                description="test description",
                tags=[self.setup_tag(), self.setup_tag()],
            ),
        ]

        response = self.client.get(reverse("linkding:feeds.all", args=[self.token.key]))
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, bookmarks)

    def test_with_limit(self):
        self.setup_numbered_bookmarks(200)

        # without limit - defaults to 100
        response = self.client.get(reverse("linkding:feeds.all", args=[self.token.key]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=100)

        # with increased limit
        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?limit=200"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=200)

        # with decreased limit
        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?limit=5"
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=5)

    @unittest.skipIf(
        settings.LD_DB_ENGINE == "postgres",
        "Postgres does not allow NUL in text columns",
    )
    def test_strip_control_characters(self):
        self.setup_bookmark(
            title="test\n\r\t\0\x08title", description="test\n\r\t\0\x08description"
        )
        response = self.client.get(reverse("linkding:feeds.all", args=[self.token.key]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "<item>", count=1)
        self.assertContains(response, "<title>test\n\r\ttitle</title>", count=1)
        self.assertContains(
            response, "<description>test\n\r\tdescription</description>", count=1
        )

    def test_sanitize_with_none_text(self):
        self.assertEqual("", sanitize(None))

    def test_with_bundle(self):
        tag1 = self.setup_tag()
        visible_bookmarks = [
            self.setup_bookmark(tags=[tag1]),
            self.setup_bookmark(tags=[tag1]),
        ]

        self.setup_bookmark()
        self.setup_bookmark()

        bundle = self.setup_bundle(all_tags=tag1.name)

        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key])
            + f"?bundle={bundle.id}"
        )
        self.assertEqual(response.status_code, 200)
        self.assertFeedItems(response, visible_bookmarks)

    def test_with_bundle_not_owned_by_user(self):
        other_user = User.objects.create_user(
            "otheruser", "otheruser@example.com", "password123"
        )
        other_bundle = self.setup_bundle(user=other_user, search="test")

        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key])
            + f"?bundle={other_bundle.id}"
        )
        self.assertEqual(response.status_code, 404)

    def test_with_invalid_bundle_id(self):
        self.setup_bookmark(title="test bookmark")

        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?bundle=999999"
        )
        self.assertEqual(response.status_code, 404)

    def test_with_non_numeric_bundle_id(self):
        self.setup_bookmark(title="test bookmark")

        response = self.client.get(
            reverse("linkding:feeds.all", args=[self.token.key]) + "?bundle=invalid"
        )
        self.assertEqual(response.status_code, 404)

    def get_descriptions(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        root = ElementTree.fromstring(response.content)
        return {
            item.findtext("link"): item.findtext("description") or ""
            for item in root.iter("item")
        }

    def get_feed_urls(self):
        return [
            reverse("linkding:feeds.all", args=[self.token.key]),
            reverse("linkding:feeds.unread", args=[self.token.key]),
            reverse("linkding:feeds.shared", args=[self.token.key]),
            reverse("linkding:feeds.public_shared"),
        ]

    def setup_notes_bookmarks(self):
        user = self.get_or_create_test_user()
        user.profile.enable_sharing = True
        user.profile.enable_public_sharing = True
        user.profile.save()
        return [
            self.setup_bookmark(
                unread=True, shared=True, description="desc", notes="**a**\n- b"
            ),
            self.setup_bookmark(unread=True, shared=True, notes="only note"),
            self.setup_bookmark(unread=True, shared=True, description="a <b> & c"),
        ]

    def test_notes_parameter(self):
        both, note_only, no_note = self.setup_notes_bookmarks()

        for url in self.get_feed_urls():
            with self.subTest(url=url):
                self.assertEqual(
                    self.get_descriptions(url + "?notes=yes"),
                    {
                        both.url: "desc\n\n**a**\n- b",
                        note_only.url: "only note",
                        no_note.url: "a <b> & c",
                    },
                )

    def test_without_notes_parameter(self):
        both, note_only, no_note = self.setup_notes_bookmarks()

        for url in self.get_feed_urls():
            for query in ["", "?notes=no", "?notes=", "?notes=YES"]:
                with self.subTest(url=url + query):
                    # request with notes first to check that the flag does not stick
                    self.get_descriptions(url + "?notes=yes")
                    self.assertEqual(
                        self.get_descriptions(url + query),
                        {
                            both.url: "desc",
                            note_only.url: "",
                            no_note.url: "a <b> & c",
                        },
                    )

    def test_notes_respect_sharing_settings(self):
        public_user = self.setup_user(enable_sharing=True, enable_public_sharing=True)
        sharing_user = self.setup_user(enable_sharing=True)
        private_user = self.setup_user(enable_public_sharing=True)
        public = self.setup_bookmark(user=public_user, shared=True, notes="public")
        shared = self.setup_bookmark(user=sharing_user, shared=True, notes="shared")
        self.setup_bookmark(user=public_user, notes="unshared")
        self.setup_bookmark(user=private_user, shared=True, notes="disabled")
        all_url, unread_url, shared_url, public_url = self.get_feed_urls()

        self.assertEqual(self.get_descriptions(all_url + "?notes=yes"), {})
        self.assertEqual(self.get_descriptions(unread_url + "?notes=yes"), {})
        self.assertEqual(
            self.get_descriptions(shared_url + "?notes=yes"),
            {public.url: "public", shared.url: "shared"},
        )
        self.assertEqual(
            self.get_descriptions(public_url + "?notes=yes"), {public.url: "public"}
        )

    def test_notes_with_unknown_feed_token(self):
        for name in ["all", "unread", "shared"]:
            url = reverse(f"linkding:feeds.{name}", args=["foo"])
            response = self.client.get(url + "?notes=yes")
            self.assertEqual(response.status_code, 404)

    @unittest.skipIf(
        settings.LD_DB_ENGINE == "postgres",
        "Postgres does not allow NUL in text columns",
    )
    def test_notes_strip_control_characters(self):
        bookmark = self.setup_bookmark(notes="test\n\t\0\x08\x0bnote")
        url = self.get_feed_urls()[0]

        self.assertEqual(
            self.get_descriptions(url + "?notes=yes"), {bookmark.url: "test\n\tnote"}
        )

    def test_notes_escape_html(self):
        bookmark = self.setup_bookmark(notes="before <script>alert(1)</script> after")
        url = self.get_feed_urls()[0]

        description = self.get_descriptions(url + "?notes=yes")[bookmark.url]

        self.assertNotIn("<script", description)
        self.assertEqual(
            description, "before &lt;script&gt;alert(1)&lt;/script&gt; after"
        )
