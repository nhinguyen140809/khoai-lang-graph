"""A size is read with its unit, and a number without one is refused."""

from __future__ import annotations

import pytest
from pydantic import ByteSize, TypeAdapter, ValidationError

from khoailanggraph.shared.quantities.size import Size, size_text

SIZE: TypeAdapter[ByteSize] = TypeAdapter(Size)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("500B", 500),
        ("200KB", 200_000),
        ("1KiB", 1024),
        ("10MB", 10_000_000),
        ("10MiB", 10_485_760),
    ],
)
def test_a_size_is_read_with_its_unit(text: str, expected: int) -> None:
    assert SIZE.validate_python(text) == expected


@pytest.mark.parametrize("value", [10, "10", "10 megabytes", "MB", "", "-5MB", "0MB", None])
def test_what_is_not_an_amount_with_a_unit_is_refused(value: object) -> None:
    with pytest.raises(ValidationError):
        SIZE.validate_python(value)


def test_a_size_is_shown_with_its_unit() -> None:
    assert size_text(SIZE.validate_python("10MB")) == "10 MB"
    assert size_text(SIZE.validate_python("1.5MB")) == "1.5 MB"
    assert size_text(SIZE.validate_python("10MiB")) == "10 MiB"
