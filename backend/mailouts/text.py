"""The fill-ins a mailout's subject and text may use."""

import re

from django.utils import translation
from django.utils.formats import date_format
from django.utils.translation import gettext as _

FILL_INS = ("name", "event", "dates")
_FILL_IN = re.compile(r"\{([^{}\s]*)\}")


def unknown_fill_ins(text: str) -> list[str]:
    """What is written like a fill-in but is not one, such as a misspelling."""
    return [name for name in _FILL_IN.findall(text) if name not in FILL_INS]


def fill_in(text: str, event, *, name: str, locale: str) -> str:
    with translation.override(locale):
        start, end = (
            date_format(d, "j F Y") for d in (event.start_date, event.end_date)
        )
        values = {
            "name": name,
            "event": event.name,
            "dates": start
            if start == end
            else _("%(start)s to %(end)s") % {"start": start, "end": end},
        }
    return _FILL_IN.sub(lambda m: values.get(m[1], m[0]), text)


def one_line(text: str) -> str:
    """A subject cannot hold a line break, and a filled-in name might."""
    return " ".join(text.split())
