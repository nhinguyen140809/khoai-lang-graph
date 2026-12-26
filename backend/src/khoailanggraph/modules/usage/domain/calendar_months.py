"""Calendar days and months in UTC, written as ISO 8601 dates: `YYYY-MM-DD` and `YYYY-MM`.

These are values that an API reads and writes, such as the month of a report or the key of a day;
how a date is shown to a person is not decided here.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime

_ISO_DAY_FORMAT = "%Y-%m-%d"
_ISO_MONTH_FORMAT = "%Y-%m"
_ISO_MONTH = re.compile(r"^(\d{4})-(0[1-9]|1[0-2])$")
_MONTHS_IN_YEAR = 12


def iso_day(moment: datetime) -> str:
    """The day of a moment, as `YYYY-MM-DD`."""
    return moment.strftime(_ISO_DAY_FORMAT)


def iso_month(moment: datetime) -> str:
    """The month of a moment, as `YYYY-MM`."""
    return moment.strftime(_ISO_MONTH_FORMAT)


def is_iso_month(text: str) -> bool:
    """Whether a text is a month written as `YYYY-MM`."""
    return _ISO_MONTH.match(text) is not None


def month_bounds(year: int, month: int) -> tuple[datetime, datetime]:
    """The first moment of a calendar month in UTC and the first moment of the next month."""
    start = datetime(year, month, 1, tzinfo=UTC)
    next_year, next_month = (year + 1, 1) if month == _MONTHS_IN_YEAR else (year, month + 1)
    return start, datetime(next_year, next_month, 1, tzinfo=UTC)


def month_of(moment: datetime) -> tuple[datetime, datetime]:
    """The bounds of the calendar month in UTC that a moment falls in."""
    return month_bounds(moment.year, moment.month)


def iso_month_bounds(text: str) -> tuple[datetime, datetime]:
    """The bounds of a month written as `YYYY-MM`; a ValueError for any other text."""
    found = _ISO_MONTH.match(text)
    if found is None:
        msg = f"not a month written as YYYY-MM: {text!r}"
        raise ValueError(msg)
    return month_bounds(int(found.group(1)), int(found.group(2)))
