"""Fields of a record as Markdown, for the pages of a run."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterator


def words(name: str) -> str:
    """A field name as words: `review_status` is "Review status"."""
    return name.replace("_", " ").capitalize()


def one_line(value: object) -> str:
    """A value on one line, so that it does not break a list or a table."""
    return " ".join(str(value).split())


def field_lines(name: str, value: object, depth: int = 0) -> Iterator[str]:
    """A field as a list entry, with its parts below it; nothing for an empty one."""
    if value in (None, "", [], {}):
        return
    indent = "  " * depth
    if isinstance(value, dict):
        yield f"{indent}- {name}:"
        for part, inner in value.items():
            yield from field_lines(words(part), inner, depth + 1)
    elif isinstance(value, list):
        yield f"{indent}- {name}:"
        for number, inner in enumerate(value, 1):
            if isinstance(inner, dict | list):
                yield from field_lines(str(number), inner, depth + 1)
            else:
                yield f"{indent}  - {one_line(inner)}"
    else:
        yield f"{indent}- {name}: {one_line(value)}"
