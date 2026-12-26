"""A length of time that a person writes with its unit, such as `500ms`, `30s` or `1m30s`."""

from __future__ import annotations

import re
from datetime import timedelta
from typing import Annotated

from pydantic import BeforeValidator, Field

_UNITS = {
    "ms": timedelta(milliseconds=1),
    "s": timedelta(seconds=1),
    "m": timedelta(minutes=1),
    "h": timedelta(hours=1),
    "d": timedelta(days=1),
}
_PART = re.compile(rf"(\d+(?:\.\d+)?)({'|'.join(_UNITS)})")
_WHOLE = re.compile(rf"(?:{_PART.pattern})+")


def parse_duration(value: object) -> timedelta:
    """The length of time that a text names; a number without a unit is refused, since nothing says
    what it counts."""
    if isinstance(value, timedelta):
        return value
    text = str(value).strip()
    if not _WHOLE.fullmatch(text):
        msg = f"{text!r} is not a duration: write a number and one of the units {', '.join(_UNITS)}"
        raise ValueError(msg)
    return sum((float(count) * _UNITS[unit] for count, unit in _PART.findall(text)), timedelta())


# The type of a field that holds such a length, above zero.
Duration = Annotated[timedelta, BeforeValidator(parse_duration), Field(gt=timedelta(0))]
