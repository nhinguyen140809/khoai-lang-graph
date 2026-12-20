"""How a read writes what it found: short lines, with what does not fit cut or named."""

from __future__ import annotations

import json

# The caps that keep an answer short enough to read in the prompt of the next round.
ANSWER_LIMIT = 1800
LIST_LIMIT = 40
FIELD_LIMIT = 220

# One item that a person names is read whole, so it has room that a list does not: a profile or a
# requirement says its priorities and its background in the last fields.
ITEM_LIMIT = 6000
ITEM_FIELD_LIMIT = 1500

TITLE_FIELDS = ("title", "name", "statement", "description", "check")


def loads(blob: bytes | None) -> object:
    """The JSON of a stored column; an empty object when it cannot be read."""
    try:
        return json.loads((blob or b"{}").decode("utf-8"))
    except ValueError:
        return {}


def cap(text: str, limit: int = ANSWER_LIMIT) -> str:
    """The text, cut at the limit."""
    return text if len(text) <= limit else text[:limit].rstrip() + " …"


def one_line(value: object) -> str:
    """A value of a field on one line: a text as it is, anything else as JSON."""
    if isinstance(value, str):
        return " ".join(value.split())
    return json.dumps(value, ensure_ascii=False)


def fields_of(content: object) -> list[tuple[str, str]]:
    """The fields of one item as named lines, the ones a person reads first at the top."""
    if not isinstance(content, dict):
        return [("", cap(one_line(content), ITEM_FIELD_LIMIT))]
    named = [name for name in TITLE_FIELDS if name in content]
    rest = [name for name in content if name not in named]
    return [
        (name, f"- {name}: {cap(one_line(content[name]), ITEM_FIELD_LIMIT)}")
        for name in [*named, *rest]
        if content[name] not in (None, "", [], {})
    ]


def fit(head: str, fields: list[tuple[str, str]], limit: int) -> str:
    """The head and as many whole fields as fit, naming the fields that are left out."""
    lines = [head]
    used = len(head)
    for index, (_, line) in enumerate(fields):
        if used + len(line) + 1 > limit and index > 0:
            left = ", ".join(name for name, _ in fields[index:] if name)
            lines.append(f"(not shown, too long: {left})")
            break
        lines.append(line)
        used += len(line) + 1
    return "\n".join(lines)


def whole_lines(lines: list[str], limit: int) -> list[str]:
    """The first lines that fit in the limit, none of them cut, and always at least one."""
    shown: list[str] = []
    used = 0
    for line in lines:
        used += len(line) + 1
        if used > limit and shown:
            break
        shown.append(line)
    return shown


def title_of(content: object) -> str:
    """What names an item: the first of its title fields that is filled in."""
    if not isinstance(content, dict):
        return ""
    return next((one_line(content[name]) for name in TITLE_FIELDS if content.get(name)), "")[
        :FIELD_LIMIT
    ]
