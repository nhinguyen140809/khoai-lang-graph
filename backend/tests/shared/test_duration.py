"""A duration is read with its unit, and a number without one is refused."""

from __future__ import annotations

from datetime import timedelta

import pytest
from pydantic import TypeAdapter, ValidationError

from khoailanggraph.shared.quantities.duration import Duration

DURATION: TypeAdapter[timedelta] = TypeAdapter(Duration)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("250ms", timedelta(milliseconds=250)),
        ("30s", timedelta(seconds=30)),
        ("0.5s", timedelta(milliseconds=500)),
        ("15m", timedelta(minutes=15)),
        ("24h", timedelta(hours=24)),
        ("30d", timedelta(days=30)),
        ("1m30s", timedelta(seconds=90)),
    ],
)
def test_a_duration_is_read_with_its_unit(text: str, expected: timedelta) -> None:
    assert DURATION.validate_python(text) == expected


def test_a_timedelta_is_taken_as_it_is() -> None:
    assert DURATION.validate_python(timedelta(seconds=3)) == timedelta(seconds=3)


@pytest.mark.parametrize("value", [30, 0.5, "30", "30 sec", "s", "", "-5s", "0s", None])
def test_what_is_not_a_length_of_time_with_a_unit_is_refused(value: object) -> None:
    with pytest.raises(ValidationError):
        DURATION.validate_python(value)
