"""Ways to fit a text in the space it has."""

from __future__ import annotations

ELLIPSIS = "..."


def collapse_whitespace(text: str) -> str:
    """The text on one line, with one space between its words."""
    return " ".join(text.split())


def truncate(text: str, max_chars: int) -> str:
    """The first `max_chars` characters of the text, followed by `...` when some are left out."""
    return text if len(text) <= max_chars else text[:max_chars].rstrip() + ELLIPSIS


def shorten(text: str, max_chars: int) -> str:
    """The text on one line of at most `max_chars` characters, the `...` at its end included. It is
    cut after a whole word, unless the last word takes more than half of the space."""
    line = collapse_whitespace(text)
    if len(line) <= max_chars:
        return line
    cut = line[: max_chars - len(ELLIPSIS)]
    space = cut.rfind(" ")
    if space > max_chars // 2:
        cut = cut[:space]
    return cut.rstrip(" ,;:-.") + ELLIPSIS
