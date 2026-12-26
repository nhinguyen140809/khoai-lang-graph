"""Narrowing a value of unknown type, such as one read from JSON or written by a model, to the one
type that the caller needs. Each function does one narrowing; a value of another type gives the
empty or missing value of the type asked for, never an error."""

from __future__ import annotations

from typing import SupportsFloat
from uuid import UUID


def list_or_empty(value: object) -> list[object]:
    """The entries of a list; empty when the value is not a list."""
    return list(value) if isinstance(value, list) else []


def objects_in(value: object) -> list[dict[str, object]]:
    """The entries of a list that are objects; empty when the value is not a list."""
    return [entry for entry in list_or_empty(value) if isinstance(entry, dict)]


def texts_in(value: object) -> list[str]:
    """Every entry of a list as its text; empty when the value is not a list."""
    return [str(entry) for entry in list_or_empty(value)]


def stripped_text_or_empty(value: object) -> str:
    """A text without the spaces around it; empty when the value is not a text."""
    return value.strip() if isinstance(value, str) else ""


def text_or_none(value: object) -> str | None:
    """The value as its text; None stays None."""
    return None if value is None else str(value)


def whole_number_or_none(value: object) -> int | None:
    """A whole number; None for any other value, `True` and `False` included."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def number_or_none(value: object) -> float | None:
    """A number, or a text that writes one; None for any other value."""
    if isinstance(value, bool) or not isinstance(value, (SupportsFloat, str)):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def uuid_or_none(text: str | None) -> UUID | None:
    """The UUID that a text writes; None when it writes none."""
    if text is None:
        return None
    try:
        return UUID(text)
    except ValueError:
        return None
