import re

from django.conf import settings
from django.db.backends.signals import connection_created
from django.dispatch import receiver


def sqlite_word_match(word: str, text: str | None) -> bool:
    """Whether text contains word as a whole word, ignoring case."""
    if text is None:
        return False
    # No letter, digit or combining mark directly before or after the word
    pattern = (
        rf"(?<![^\W_])(?<![\u0300-\u036f]){re.escape(word)}(?![^\W_]|[\u0300-\u036f])"
    )
    return re.search(pattern, text, re.IGNORECASE) is not None


@receiver(connection_created)
def register_sqlite_functions(connection=None, **kwargs):
    # Use a distinct name instead of regexp(), which the ICU extension replaces
    if connection.vendor == "sqlite":
        connection.connection.create_function(
            "linkding_word_match", 2, sqlite_word_match, deterministic=True
        )


@receiver(connection_created)
def extend_sqlite(connection=None, **kwargs):
    # Load ICU extension into Sqlite connection to support case-insensitive
    # comparisons with unicode characters
    if connection.vendor == "sqlite" and settings.USE_SQLITE_ICU_EXTENSION:
        connection.connection.enable_load_extension(True)
        connection.connection.load_extension(
            settings.SQLITE_ICU_EXTENSION_PATH.rstrip(".so")
        )

        with connection.cursor() as cursor:
            # Load an ICU collation for case-insensitive ordering.
            # The first param can be a specific locale, it seems that not
            # providing one will use a default collation from the ICU project
            # that works reasonably for multiple languages
            cursor.execute("SELECT icu_load_collation('', 'ICU');")
