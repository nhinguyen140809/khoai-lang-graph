"""How the items of each kind are numbered.

The content schema of a kind says it: a prefix (`x-key-prefix`), one of several prefixes that share
a count (`x-key-prefix-by`), or a number inside the key of the item that the artifact is about
(`x-key-within`). How a key is written is in `shared/numbered_keys.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from itertools import chain
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.artifacts.domain.content.registry import (
    ITEM_CONTENT_MODELS,
    schema_dict,
)
from khoailanggraph.shared.ids.numbered_keys import nested_key, numbered_key, numbered_keys_in
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


@dataclass(frozen=True, slots=True)
class ItemPlace:
    """Where a new item goes, as far as its key depends on it."""

    project_id: ProjectId
    # How many items its artifact ever had.
    items_before: int
    # The key of the item that its artifact is about, if any.
    subject_key: str | None = None


class ItemKeys(Protocol):
    """Gives a new item its key."""

    def next_key(self, kind: ItemKind, content: Mapping[str, object], place: ItemPlace) -> str:
        """The key of a new item of a kind; a key is given once."""

    def give_back(self) -> None:
        """Give back the numbers of the keys given so far, whose items will never be saved, so
        that the same work done again gets the same keys."""


class KeyNumbers(Protocol):
    """Gives the running numbers of the item keys."""

    def next_number(self, project_id: ProjectId, counter: str) -> int:
        """The next number of a counter of a project; a number is given once."""

    def give_back(self) -> None:
        """Give back the numbers given so far, when no number was given after them."""


class SchemaItemKeys(ItemKeys):
    """Numbers the items as the content schema of their kind says."""

    def __init__(self, numbers: KeyNumbers) -> None:
        self._numbers = numbers

    def next_key(self, kind: ItemKind, content: Mapping[str, object], place: ItemPlace) -> str:
        """The key of a new item of a kind; a key is given once."""
        schema = schema_dict(kind)
        if schema.get("x-key-within") is not None:
            if place.subject_key is None:
                msg = f"the key of a {kind} needs the item that its artifact is about"
                raise ValueError(msg)
            return nested_key(place.subject_key, place.items_before + 1)
        by = schema.get("x-key-prefix-by")
        if by is None:
            prefix = counter = str(schema["x-key-prefix"])
        else:
            prefix, counter = by["prefixes"][content[by["field"]]], by["counter"]
        return numbered_key(prefix, self._numbers.next_number(place.project_id, counter))

    def give_back(self) -> None:
        """See the port."""
        self._numbers.give_back()


@cache
def key_prefixes(kind: ItemKind) -> tuple[str, ...]:
    """The prefixes that the keys of a kind may have; none for a kind that is numbered inside
    another key."""
    schema = schema_dict(kind)
    by, prefix = schema.get("x-key-prefix-by"), schema.get("x-key-prefix")
    if by is not None:
        return tuple(by["prefixes"].values())
    return () if prefix is None else (prefix,)


def keys_in(text: str) -> list[str]:
    """The item keys that a text names, each once, in their full form: `req-2` is `REQ-002`."""
    kinds = map(ItemKind, ITEM_CONTENT_MODELS)
    return numbered_keys_in(text, chain.from_iterable(map(key_prefixes, kinds)))
