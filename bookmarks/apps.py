from django.apps import AppConfig
from django.conf import settings


class BookmarksConfig(AppConfig):
    name = "bookmarks"

    def ready(self):
        # Register signal handlers
        # noinspection PyUnusedImports
        import bookmarks.signals  # noqa: F401

        if settings.SENTRY_DSN:
            from bookmarks.services import error_reporting

            error_reporting.start()
