"""Readable keys that end in a running number: how they are written, and how they are read again.

Two forms: a prefix and a number (`ABC-001`), and a number inside another key (`ABC-001#12`). What
the prefixes stand for and where the numbers come from is up to the caller.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable

# A shorter number is filled up with zeros, so that keys line up and sort; a longer one stays whole.
NUMBER_WIDTH = 3
_INSIDE = "#"


def numbered_key(prefix: str, number: int) -> str:
    """The key of a prefix and a number: `ABC` and 1 are `ABC-001`."""
    return f"{prefix}-{number:0{NUMBER_WIDTH}d}"


def nested_key(outer: str, number: int) -> str:
    """The key of the entry with a number inside the thing with the key `outer`: `ABC-001#12`."""
    return f"{outer}{_INSIDE}{number}"


def nested_number(nested: str) -> int:
    """The number that a nested key ends in; 0 for a key without one."""
    _, _, number = nested.rpartition(_INSIDE)
    return int(number) if number.isdigit() else 0


def numbered_keys_in(text: str, prefixes: Iterable[str]) -> list[str]:
    """The keys with one of the prefixes that a text names, each once, in their full form: `abc-2`
    is `ABC-002`."""
    choices = "|".join(sorted(re.escape(prefix) for prefix in prefixes))
    if not choices:
        return []
    named = re.finditer(rf"(?<![\w-])({choices})-(\d+)(?!\w)", text, re.IGNORECASE)
    return list(dict.fromkeys(numbered_key(match[1].upper(), int(match[2])) for match in named))
