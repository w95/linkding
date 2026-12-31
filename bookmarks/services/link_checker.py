"""
Checks whether bookmarked links are still reachable.

A link is only reported as broken if there is clear evidence for it. Anything
that leaves it in doubt is reported as unknown.
"""

import logging
import socket
from urllib.parse import urlparse

from django.utils import timezone
from urllib3.exceptions import MaxRetryError, NameResolutionError

from bookmarks.models import Bookmark
from bookmarks.services import http_client
from bookmarks.services.website_loader import fake_request_headers

logger = logging.getLogger(__name__)

TIMEOUT = 10


def check_bookmark(bookmark: Bookmark):
    """
    Checks the bookmark's URL and stores the result. Does not change any other
    fields, and discards the result if the URL was changed during the check.
    """
    url = bookmark.url
    link_status = check_url(url)

    Bookmark.objects.filter(pk=bookmark.pk, url=url).update(
        link_status=link_status, link_checked_at=timezone.now()
    )


def check_url(url: str) -> str:
    try:
        if urlparse(url).scheme.lower() not in ("http", "https"):
            return Bookmark.LINK_STATUS_UNKNOWN

        # Some sites refuse HEAD requests, or answer them with an error, so
        # only a successful response is conclusive
        try:
            with _request("HEAD", url) as response:
                if _is_success(response.status_code):
                    return Bookmark.LINK_STATUS_OK
        except Exception as error:
            logger.debug(f"HEAD request failed. url={url}", exc_info=error)

        # The body is never read, leaving the context closes the connection
        with _request("GET", url, stream=True) as response:
            if _is_success(response.status_code):
                return Bookmark.LINK_STATUS_OK
            if response.status_code in (404, 410):
                return Bookmark.LINK_STATUS_BROKEN
            return Bookmark.LINK_STATUS_UNKNOWN
    except Exception as error:
        if _is_unknown_host(error):
            return Bookmark.LINK_STATUS_BROKEN
        logger.info(f"Could not check link. url={url} error={error}")
        return Bookmark.LINK_STATUS_UNKNOWN


def _request(method: str, url: str, **kwargs):
    send = http_client.head if method == "HEAD" else http_client.get
    return send(
        url,
        headers=fake_request_headers(),
        timeout=TIMEOUT,
        allow_redirects=True,
        **kwargs,
    )


def _is_success(status_code: int) -> bool:
    return 200 <= status_code < 300


def _is_unknown_host(error: Exception) -> bool:
    """
    Returns whether the request failed because the host name does not exist.
    Other resolver errors, such as temporary failures, do not count.
    """
    if not isinstance(error, http_client.ConnectionError) or not error.args:
        return False
    retry_error = error.args[0]
    if not isinstance(retry_error, MaxRetryError):
        return False
    reason = retry_error.reason
    if not isinstance(reason, NameResolutionError):
        return False
    cause = reason.__cause__
    return isinstance(cause, socket.gaierror) and cause.errno == socket.EAI_NONAME
