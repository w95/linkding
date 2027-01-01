import io
import json
import os
import subprocess
import sys
from unittest.mock import patch

import sentry_sdk
from django.conf import settings
from django.core.wsgi import get_wsgi_application
from django.test import TestCase, override_settings
from django.urls import reverse
from huey.contrib.djhuey import HUEY as huey
from huey.signals import SIGNAL_ERROR
from sentry_sdk.transport import Transport

from bookmarks.models import FeedToken
from bookmarks.services import error_reporting, tasks
from bookmarks.tests.helpers import BookmarkFactoryMixin
from bookmarks.utils import app_version

EMAIL = "planted@private.example"
URL = "https://planted-bookmark.example/secret-page"
PLANTED = ["planted", "private.example", "secret-page"]


class PretendTransport(Transport):
    def __init__(self):
        super().__init__()
        self.envelopes = []

    def capture_envelope(self, envelope):
        self.envelopes.append(envelope)


def fail(*args, **kwargs):
    email, url = EMAIL, URL  # noqa: F841
    raise RuntimeError(f"Broken for {email} at {url}")


@override_settings(SENTRY_DSN="https://key@sentry.invalid/1")
class ErrorReportingTestCase(TestCase, BookmarkFactoryMixin):
    def setUp(self):
        self.transport = PretendTransport()
        error_reporting.start(transport=self.transport)
        self.addCleanup(sentry_sdk.get_global_scope().set_client, None)
        self.addCleanup(
            huey.disconnect_signal, error_reporting.report_task_error, SIGNAL_ERROR
        )

    def request(self, method, path, query="", body=None, **headers):
        # The test client does not use the handler that runs in production
        body = json.dumps(body).encode() if body else b""
        environ = {
            "REQUEST_METHOD": method,
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "CONTENT_TYPE": "application/json",
            "CONTENT_LENGTH": str(len(body)),
            "SERVER_NAME": "testserver",
            "SERVER_PORT": "80",
            "REMOTE_ADDR": "203.0.113.7",
            "wsgi.input": io.BytesIO(body),
            "wsgi.errors": io.StringIO(),
            "wsgi.url_scheme": "http",
            **headers,
        }
        statuses = []
        response = get_wsgi_application()(
            environ, lambda status, headers, exc_info=None: statuses.append(status)
        )
        b"".join(response)
        response.close()
        return int(statuses[0].split()[0])

    def sent_event(self):
        # One event, and nothing else such as traces or sessions
        types = [i.type for e in self.transport.envelopes for i in e.items]
        self.assertEqual(types, ["event"])
        return self.transport.envelopes[0].get_event()

    def assertNothingPrivate(self, *more):
        sent = b"".join(e.serialize() for e in self.transport.envelopes).decode()
        for text in [*PLANTED, *more]:
            self.assertNotIn(text, sent)

    def test_reports_request_error_without_personal_data(self):
        user = self.get_or_create_test_user()
        user.email = EMAIL
        user.save()
        token = self.setup_api_token()

        with patch("bookmarks.services.bookmarks.create_bookmark", fail):
            status = self.request(
                "POST",
                reverse("linkding:bookmark-list"),
                query=f"q={EMAIL}",
                body={"url": URL, "notes": EMAIL},
                HTTP_AUTHORIZATION=f"Token {token.key}",
                HTTP_COOKIE=f"name={EMAIL}",
                HTTP_REFERER=URL,
                HTTP_X_PERSON=EMAIL,
                HTTP_USER_AGENT="PlantedBrowser",
            )

        self.assertEqual(status, 500)
        event = self.sent_event()
        exception = event["exception"]["values"][-1]
        self.assertEqual(exception["type"], "RuntimeError")
        self.assertEqual(exception["value"], "Broken for [removed] at [removed]")
        self.assertEqual(exception["stacktrace"]["frames"][-1]["function"], "fail")
        self.assertEqual(event["request"], {"method": "POST", "url": "/api/bookmarks/"})
        self.assertFalse(event.get("breadcrumbs", {}).get("values"))
        self.assertEqual(event["environment"], "production")
        self.assertEqual(event["release"], app_version)
        self.assertNothingPrivate(
            token.key, user.username, "203.0.113.7", "PlantedBrowser", '"vars"'
        )

    def test_does_not_send_feed_key(self):
        token = FeedToken.objects.create(user=self.get_or_create_test_user())

        with patch("bookmarks.queries.query_bookmarks", fail):
            path = reverse("linkding:feeds.all", args=[token.key])
            status = self.request("GET", path, query=f"q={EMAIL}")

        self.assertEqual(status, 500)
        event = self.sent_event()
        self.assertEqual(event["request"]["url"], "/feeds/{feed_key}/all")
        self.assertNothingPrivate(token.key)

    def test_removes_host_and_path_from_messages_of_urllib3(self):
        event = {
            "exception": {
                "values": [
                    {
                        "value": "HTTPSConnectionPool(host='planted.example', port=443): "
                        "Max retries exceeded with url: /secret-page (Caused by X)"
                    }
                ]
            }
        }

        error_reporting.remove_private_data(event, {})

        value = event["exception"]["values"][0]["value"]
        self.assertNotIn("planted", value)
        self.assertNotIn("secret-page", value)
        self.assertIn("Max retries exceeded", value)

    def test_reports_background_task_error(self):
        bookmark = self.setup_bookmark(url=URL, title=EMAIL)
        huey.immediate = True
        self.addCleanup(setattr, huey, "immediate", False)

        with patch("bookmarks.services.favicon_loader.load_favicon", fail):
            task = tasks._load_favicon_task.s(bookmark.id)
            task.retries = 0
            huey.enqueue(task)

        event = self.sent_event()
        exception = event["exception"]["values"][-1]
        self.assertEqual(exception["type"], "RuntimeError")
        functions = [f["function"] for f in exception["stacktrace"]["frames"]]
        self.assertIn("_load_favicon_task", functions)
        self.assertNothingPrivate('"vars"')

    def test_does_not_change_queued_tasks(self):
        # Otherwise a version without error reporting could not run them
        self.addCleanup(huey.storage.flush_queue)

        tasks._load_favicon_task(1)

        self.assertEqual(huey.pending()[-1].data, ((1,), {}))

    def test_does_not_report_handled_errors_and_normal_requests(self):
        with patch("bookmarks.views.health.connections") as connections:
            connections["default"].ensure_connection.side_effect = Exception(URL)
            self.assertEqual(self.request("GET", "/health"), 500)
        self.assertEqual(self.request("GET", "/health"), 200)
        self.assertEqual(self.request("GET", "/does-not-exist"), 404)

        self.assertEqual(self.transport.envelopes, [])


class ErrorReportingOptionTestCase(TestCase):
    def start(self, **env):
        code = (
            "import sys, django; django.setup()\n"
            "loaded = 'sentry_sdk' in sys.modules\n"
            "if loaded: import sentry_sdk\n"
            "options = sentry_sdk.get_client().options if loaded else {}\n"
            "print(loaded, options.get('environment'), options.get('release'))"
        )
        inherited = {k: v for k, v in os.environ.items() if "SENTRY" not in k}
        result = subprocess.run(
            [sys.executable, "-c", code],
            env={**inherited, **env},
            cwd=settings.BASE_DIR,
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout.split()

    def test_loads_nothing_without_dsn(self):
        self.assertEqual(self.start(), ["False", "None", "None"])
        self.assertEqual(self.start(SENTRY_DSN=""), ["False", "None", "None"])

    def test_starts_with_dsn(self):
        dsn = "https://key@sentry.invalid/1"
        self.assertEqual(
            self.start(SENTRY_DSN=dsn), ["True", "production", app_version]
        )
        self.assertEqual(
            self.start(SENTRY_DSN=dsn, SENTRY_ENVIRONMENT="staging"),
            ["True", "staging", app_version],
        )
