"""Days and months are written and read as ISO 8601 dates, in UTC."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from khoailanggraph.modules.runs.infrastructure import calendar_months


def test_a_moment_reads_as_its_iso_day_and_month() -> None:
    moment = datetime(2026, 3, 7, 23, 59, tzinfo=UTC)
    assert calendar_months.iso_day(moment) == "2026-03-07"
    assert calendar_months.iso_month(moment) == "2026-03"


@pytest.mark.parametrize(
    ("text", "is_month"), [("2026-12", True), ("2026-13", False), ("26-01", False)]
)
def test_only_a_real_month_is_an_iso_month(text: str, *, is_month: bool) -> None:
    assert calendar_months.is_iso_month(text) is is_month


def test_december_ends_at_the_first_moment_of_the_next_year() -> None:
    assert calendar_months.iso_month_bounds("2026-12") == (
        datetime(2026, 12, 1, tzinfo=UTC),
        datetime(2027, 1, 1, tzinfo=UTC),
    )


def test_a_text_that_is_not_a_month_has_no_bounds() -> None:
    with pytest.raises(ValueError, match="YYYY-MM"):
        calendar_months.iso_month_bounds("2026-1")
