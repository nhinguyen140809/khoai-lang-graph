"""An amount of data that a person writes with its unit, such as `200KB` or `10MB`."""

from __future__ import annotations

from typing import Annotated

from pydantic import BeforeValidator, ByteSize, Field


def _with_unit(value: object) -> object:
    """Refuse a number without a unit, since nothing says what it counts."""
    if isinstance(value, ByteSize):
        return value
    text = str(value).strip()
    if not text.upper().endswith("B"):
        msg = f"{text!r} is not a size: write a number and a unit, such as 200KB or 10MB"
        raise ValueError(msg)
    return text


# The type of a field that holds such an amount, above zero: an integer of bytes. KB and MB count in
# thousands, KiB and MiB in 1024.
Size = Annotated[ByteSize, BeforeValidator(_with_unit), Field(gt=0)]


def size_text(size: ByteSize) -> str:
    """The size as a person reads it, in the units it was most likely written in: `10 MiB` for a
    multiple of 1024, else `10 MB`."""
    binary = size > 0 and size % 1024 == 0
    return size.human_readable(decimal=not binary, separator=" ").replace(".0 ", " ")
