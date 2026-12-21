"""A closed list of values, and how a value that somebody wrote compares to it."""

from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import get_close_matches

_SEPARATORS = re.compile(r"[\s_-]+")
_OUTER_MARKS = " .,;:!\"'`"


def plain_form(value: str) -> str:
    """The words of a value alone: case, outer punctuation and the way words are joined are left
    out, since none of them changes what the value means."""
    return _SEPARATORS.sub(" ", value).strip(_OUTER_MARKS).casefold()


@dataclass(frozen=True)
class Vocabulary:
    """The allowed values of a field, spelled as the list spells them."""

    values: tuple[str, ...]

    def same_as(self, value: str) -> str | None:
        """The allowed value that differs from `value` in its form at most. None when there is
        none, or more than one."""
        if value in self.values:
            return value
        form = plain_form(value)
        same = [allowed for allowed in self.values if plain_form(allowed) == form]
        return same[0] if len(same) == 1 else None

    def closest_to(self, value: str, count: int = 1) -> tuple[str, ...]:
        """At most `count` allowed values that read like `value`, the closest first. They are a
        hint for whoever wrote the value, and never replace it."""
        by_form = {plain_form(allowed): allowed for allowed in self.values}
        return tuple(by_form[form] for form in get_close_matches(plain_form(value), by_form, count))
