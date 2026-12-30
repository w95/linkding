import datetime
import io
from unittest.mock import patch

import openpyxl
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from bookmarks.tests.helpers import BookmarkFactoryMixin

XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class SettingsExportXlsxViewTestCase(TestCase, BookmarkFactoryMixin):
    def setUp(self) -> None:
        user = self.get_or_create_test_user()
        self.client.force_login(user)

    def export_sheet(self):
        response = self.client.get(reverse("linkding:settings.export_xlsx"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["content-type"], XLSX_CONTENT_TYPE)
        workbook = openpyxl.load_workbook(io.BytesIO(response.content))
        self.assertEqual(workbook.sheetnames, ["Bookmarks"])
        return workbook["Bookmarks"]

    def export_rows(self):
        rows = self.export_sheet().iter_rows(min_row=2, values_only=True)
        return {row[0]: row for row in rows}

    def test_should_export_columns(self):
        added = datetime.datetime(
            2023,
            5,
            15,
            14,
            30,
            45,
            tzinfo=datetime.timezone(datetime.timedelta(hours=2)),
        )
        modified = datetime.datetime(2023, 6, 1, 8, 0, 0, tzinfo=datetime.UTC)
        self.setup_bookmark(
            url="https://example.com/a",
            title="Title",
            description="Description",
            notes="Notes",
            tags=[self.setup_tag(name="b"), self.setup_tag(name="a")],
            unread=True,
            added=added,
            modified=modified,
        )

        sheet = self.export_sheet()
        rows = list(sheet.iter_rows(values_only=True))

        self.assertEqual(
            rows,
            [
                (
                    "URL",
                    "Title",
                    "Description",
                    "Notes",
                    "Tags",
                    "Unread",
                    "Shared",
                    "Archived",
                    "Date added (UTC)",
                    "Date modified (UTC)",
                ),
                (
                    "https://example.com/a",
                    "Title",
                    "Description",
                    "Notes",
                    "a, b",
                    "Yes",
                    "No",
                    "No",
                    datetime.datetime(2023, 5, 15, 12, 30, 45),
                    datetime.datetime(2023, 6, 1, 8, 0, 0),
                ),
            ],
        )
        self.assertTrue(sheet["I2"].is_date)
        self.assertEqual(sheet["I2"].number_format, "yyyy-mm-dd hh:mm:ss")
        self.assertTrue(sheet["A1"].font.bold)
        self.assertEqual(sheet.freeze_panes, "A2")

    def test_should_only_export_user_bookmarks_including_archived(self):
        other_user = self.setup_user()
        active = self.setup_bookmark(shared=True)
        archived = self.setup_bookmark(is_archived=True, tags=[self.setup_tag()])
        self.setup_bookmark(user=other_user)
        self.setup_bookmark(user=other_user, is_archived=True)

        rows = self.export_rows()

        self.assertCountEqual(rows.keys(), [active.url, archived.url])
        self.assertEqual(rows[active.url][6:8], ("Yes", "No"))
        self.assertEqual(rows[archived.url][6:8], ("No", "Yes"))
        self.assertEqual(rows[archived.url][4], archived.tag_names[0])

    def test_should_use_url_as_title_fallback(self):
        bookmark = self.setup_bookmark(title="")

        self.assertEqual(self.export_rows()[bookmark.url][1], bookmark.url)

    def test_should_store_formula_like_values_as_text(self):
        self.setup_bookmark(
            title="=1+1",
            description="#N/A",
            notes="=HYPERLINK()",
            tags=[self.setup_tag(name="=tag")],
        )

        sheet = self.export_sheet()

        for coordinate, value in [
            ("B2", "=1+1"),
            ("C2", "#N/A"),
            ("D2", "=HYPERLINK()"),
            ("E2", "=tag"),
        ]:
            self.assertEqual(sheet[coordinate].value, value)
            self.assertEqual(sheet[coordinate].data_type, "s")

    def test_should_remove_control_characters(self):
        self.setup_bookmark(
            title="ti\x00t\uffffle\ufffe",
            description="desc\x1bription",
            notes="no\x0btes\nsecond line",
            tags=[self.setup_tag(name="ta\x01g")],
        )

        sheet = self.export_sheet()

        self.assertEqual(sheet["B2"].value, "title")
        self.assertEqual(sheet["C2"].value, "description")
        self.assertEqual(sheet["D2"].value, "notes\nsecond line")
        self.assertEqual(sheet["E2"].value, "tag")

    def test_should_truncate_long_text(self):
        self.setup_bookmark(notes="x" * 40000)

        self.assertEqual(len(self.export_sheet()["D2"].value), 32767)

    def test_should_check_authentication(self):
        self.client.logout()
        url = reverse("linkding:settings.export_xlsx")
        response = self.client.get(url, follow=True)

        self.assertRedirects(response, reverse("login") + "?next=" + url)

    def test_should_show_hint_when_export_raises_error(self):
        with (
            patch(
                "bookmarks.services.exporter.export_xlsx",
                side_effect=Exception("Nope"),
            ),
            self.assertLogs("bookmarks.views.settings", level="ERROR"),
        ):
            response = self.client.get(reverse("linkding:settings.export_xlsx"))

        self.assertTemplateUsed(response, "settings/general.html")
        self.assertContains(response, '<div class="has-error">')
        self.assertContains(response, "An error occurred during bookmark export.")

    def test_filename_includes_date_and_time(self):
        fixed_time = datetime.datetime(2023, 5, 15, 14, 30, 45, tzinfo=datetime.UTC)

        with patch("bookmarks.views.settings.timezone.now", return_value=fixed_time):
            response = self.client.get(reverse("linkding:settings.export_xlsx"))

        self.assertEqual(
            response["Content-Disposition"],
            'attachment; filename="bookmarks_2023-05-15_14-30-45.xlsx"',
        )

    def test_query_count_does_not_grow_with_bookmarks(self):
        def count_queries():
            with CaptureQueriesContext(connection) as context:
                self.client.get(reverse("linkding:settings.export_xlsx"))
            return len(context.captured_queries)

        self.setup_bookmark(tags=[self.setup_tag()])
        # warm up caches that only query on the first request
        count_queries()
        initial_count = count_queries()

        for _i in range(10):
            self.setup_bookmark(tags=[self.setup_tag()])

        self.assertEqual(count_queries(), initial_count)
