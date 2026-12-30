import datetime
import html
import io
import re

from openpyxl import Workbook
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter

from bookmarks.models import Bookmark

BookmarkDocument = list[str]

XLSX_COLUMNS = [
    ("URL", 60),
    ("Title", 50),
    ("Description", 60),
    ("Notes", 60),
    ("Tags", 30),
    ("Unread", 10),
    ("Shared", 10),
    ("Archived", 10),
    ("Date added (UTC)", 20),
    ("Date modified (UTC)", 20),
]
XLSX_MAX_CELL_LENGTH = 32767
XLSX_DATE_FORMAT = "yyyy-mm-dd hh:mm:ss"
# Not covered by openpyxl's pattern, but not allowed in XML either
XLSX_NONCHARACTERS_RE = re.compile("[\ufffe\uffff]")


def export_netscape_html(bookmarks: list[Bookmark]):
    doc = []
    append_header(doc)
    append_list_start(doc)
    [append_bookmark(doc, bookmark) for bookmark in bookmarks]
    append_list_end(doc)

    return "\n\r".join(doc)


def append_header(doc: BookmarkDocument):
    doc.append("<!DOCTYPE NETSCAPE-Bookmark-file-1>")
    doc.append('<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">')
    doc.append("<TITLE>Bookmarks</TITLE>")
    doc.append("<H1>Bookmarks</H1>")


def append_list_start(doc: BookmarkDocument):
    doc.append("<DL><p>")


def append_bookmark(doc: BookmarkDocument, bookmark: Bookmark):
    url = bookmark.url
    title = html.escape(bookmark.resolved_title or "")
    desc = html.escape(bookmark.resolved_description or "")
    if bookmark.notes:
        desc += f"[linkding-notes]{html.escape(bookmark.notes)}[/linkding-notes]"
    tag_names = bookmark.tag_names
    if bookmark.is_archived:
        tag_names.append("linkding:bookmarks.archived")
    tags = ",".join(html.escape(tag) for tag in tag_names)
    toread = "1" if bookmark.unread else "0"
    private = "0" if bookmark.shared else "1"
    added = int(bookmark.date_added.timestamp())
    modified = int(bookmark.date_modified.timestamp())

    doc.append(
        f'<DT><A HREF="{url}" ADD_DATE="{added}" LAST_MODIFIED="{modified}" PRIVATE="{private}" TOREAD="{toread}" TAGS="{tags}">{title}</A>'
    )

    if desc:
        doc.append(f"<DD>{desc}")


def append_list_end(doc: BookmarkDocument):
    doc.append("</DL><p>")


def export_xlsx(bookmarks: list[Bookmark]) -> bytes:
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Bookmarks"

    sheet.append([header for header, _width in XLSX_COLUMNS])
    for index, (_header, width) in enumerate(XLSX_COLUMNS, start=1):
        sheet.cell(row=1, column=index).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"

    for row, bookmark in enumerate(bookmarks, start=2):
        values = [
            bookmark.url,
            bookmark.resolved_title,
            bookmark.resolved_description,
            bookmark.notes,
            ", ".join(bookmark.tag_names),
            "Yes" if bookmark.unread else "No",
            "Yes" if bookmark.shared else "No",
            "Yes" if bookmark.is_archived else "No",
            bookmark.date_added,
            bookmark.date_modified,
        ]
        for column, value in enumerate(values, start=1):
            cell = sheet.cell(row=row, column=column)
            if isinstance(value, datetime.datetime):
                set_xlsx_date(cell, value)
            else:
                set_xlsx_text(cell, value)

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def set_xlsx_text(cell, value: str):
    text = ILLEGAL_CHARACTERS_RE.sub("", value or "")
    text = XLSX_NONCHARACTERS_RE.sub("", text)
    cell.value = text[:XLSX_MAX_CELL_LENGTH]
    # Always store as text, otherwise values starting with "=" become formulas
    cell.data_type = "s"


def set_xlsx_date(cell, value: datetime.datetime):
    # Excel does not support timezone-aware datetimes
    cell.value = value.astimezone(datetime.UTC).replace(tzinfo=None)
    cell.number_format = XLSX_DATE_FORMAT
