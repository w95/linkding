"""
Sends unhandled errors to Sentry. Only imported if SENTRY_DSN is set.

An error report must not hold personal data. So this turns off everything that
the SDK collects by default, and only adds what is needed to find the fault.
"""

import re

import sentry_sdk
from django.conf import settings
from huey.contrib.djhuey import HUEY as huey
from huey.signals import SIGNAL_ERROR
from sentry_sdk.integrations.django import DjangoIntegration

from bookmarks.utils import app_version

OFF = {"mode": "off"}

# What a message of an exception can say about a bookmark or a person: URLs,
# email addresses, and the host and path in messages of urllib3
PRIVATE = re.compile(
    r"[a-z][a-z0-9+.-]*://\S+|[^\s@]+@[^\s@]+|(?<=host=)\S+|(?<=with url: )\S+",
    re.IGNORECASE,
)


def remove_private_data(event, hint):
    request = event.pop("request", None)
    if request:
        event["request"] = {"method": request.get("method")}
        # The route instead of the path, which can hold the key of a feed
        if event.get("transaction_info", {}).get("source") == "route":
            event["request"]["url"] = event["transaction"]
        else:
            event.pop("transaction", None)
    for exception in event.get("exception", {}).get("values", []):
        if exception.get("value"):
            exception["value"] = PRIVATE.sub("[removed]", exception["value"])
    return event


# The Huey integration of the SDK is not used, because it adds an argument to
# each queued task. A version without the SDK could then not run these tasks.
def report_task_error(signal, task, exc):
    sentry_sdk.capture_exception(exc)


def start(transport=None):
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.SENTRY_ENVIRONMENT,
        release=app_version or None,
        transport=transport,
        # Others would report handled errors from the log, and add headers to
        # requests to bookmarked websites
        default_integrations=False,
        auto_enabling_integrations=False,
        integrations=[DjangoIntegration()],
        data_collection={
            "user_info": False,
            "cookies": OFF,
            "http_headers": {"request": OFF},
            "http_bodies": [],
            "url_query_params": OFF,
            "database_query_data": False,
            "queues": False,
            "stack_frame_variables": False,
        },
        max_breadcrumbs=0,
        auto_session_tracking=False,
        before_send=remove_private_data,
    )
    huey.signal(SIGNAL_ERROR)(report_task_error)
