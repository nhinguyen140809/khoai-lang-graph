"""A rule that the code broke when the rule was added: the places that broke it form its
baseline, new code adds none, and the baseline only shrinks."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping


@dataclass(frozen=True)
class Rule:
    """One rule and its baseline.

    A place is a module, an import or a name; its size is how much it breaks the rule (a count,
    a length, or 1 for a place that breaks it or not). A place outside the baseline may have a
    size up to `allowed`; a place in the baseline may not grow past its entry. A rule that the
    code kept from the start has no baseline.
    """

    name: str
    advice: str
    find: Callable[[], Mapping[str, int]]
    baseline_name: str = ""
    baseline: Mapping[str, int] = field(default_factory=dict)
    allowed: int = 0


def each_once(places: Iterable[str]) -> dict[str, int]:
    """The places of a rule that a place breaks or not, each with the size 1."""
    return dict.fromkeys(places, 1)


def new_breaks(rule: Rule) -> dict[str, int]:
    """The places that break the rule more than the baseline lets them."""
    found = rule.find()
    return {
        place: size
        for place, size in found.items()
        if size > rule.baseline.get(place, rule.allowed)
    }


def fixed_breaks(rule: Rule) -> dict[str, int]:
    """The entries of the baseline that are now smaller than written, with what to write: their
    size now, or 0 for one to remove, since a size that every place may have needs no entry."""
    found = rule.find()
    sizes = {place: found.get(place, 0) for place in rule.baseline}
    return {
        place: size if size > rule.allowed else 0
        for place, size in sizes.items()
        if size < rule.baseline[place] or size <= rule.allowed
    }
