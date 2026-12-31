import re

from django.conf import settings
from django.core import validators


class BookmarkURLValidator(validators.URLValidator):
    """
    Extends default Django URLValidator and cancels validation if it is disabled in settings.
    This allows to switch URL validation on/off dynamically which helps with testing
    """

    # Django only accepts host names with a top level domain, and localhost. Also
    # accept single word hosts, such as https://rpi/admin. Django's hostname_re is
    # not used here, as it also matches any non-ASCII symbol or space.
    single_label_re = r"[^\W_](?:(?:[^\W_]|-){0,61}[^\W_])?"
    regex = re.compile(
        validators.URLValidator.regex.pattern.replace(
            "|localhost)", f"|localhost|{single_label_re})"
        ),
        re.IGNORECASE,
    )

    def __call__(self, value):
        if settings.LD_DISABLE_URL_VALIDATION:
            return

        super().__call__(value)
