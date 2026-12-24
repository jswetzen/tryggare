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


def _dates(start, end) -> str:
    """ "22-24 februari 2027", without repeating a month or a year."""
    last = date_format(end, "j F Y")
    if start == end:
        return last
    if start.year != end.year:
        first = "j F Y"
    elif start.month != end.month:
        first = "j F"
    else:
        return f"{start.day}\u2013{last}"
    return f"{date_format(start, first)} \u2013 {last}"


def fill_in(text: str, event, *, name: str, language: str) -> str:
    with translation.override(language):
        values = {
            "name": name,
            "event": event.name,
            "dates": _dates(event.start_date, event.end_date),
        }
    return _FILL_IN.sub(lambda m: values.get(m[1], m[0]), text)


def footer(event, unsubscribe: str, language: str) -> str:
    with translation.override(language):
        text = _(
            "You get this because you are registered for %(event)s. Here you can say "
            "no to more mailouts, without affecting your registration:"
        ) % {"event": event.name}
    return f"\n\n--\n{text}\n{unsubscribe}\n"


def one_line(text: str) -> str:
    """A subject cannot hold a line break, and a filled-in name might."""
    return " ".join(text.split())
