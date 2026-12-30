"""What a search of the items reads of an item, and how much each part of it counts: the key, the
field that names the item, and the other fields that hold words that someone wrote."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import layout_of

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.kernel.aggregate_ids import ItemId
    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

# How much a match counts in each part of an item. A reader names an item by its key or its
# title, so a match there says more than one in a long field. The values are tuned on the
# labeled queries of the tests.
KEY_WEIGHT = 4.0
TITLE_WEIGHT = 2.0
TEXT_FIELD_WEIGHT = 1.0
# The name under which a match of the key is given back, beside the names of the fields.
KEY_FIELD = "key"
# The texts of a list field, one per line, so that a phrase does not run from one to the next.
_LIST_SEPARATOR = "\n"


class SearchableItem(Protocol):
    """What a search reads of an item. An item entry has it, and so does a thin wrapper around an
    item that a step has not saved yet."""

    @property
    def id(self) -> ItemId:
        """The id of the item, given back with its rank."""
        ...

    @property
    def kind(self) -> ItemKind:
        """The kind of the item, which says which fields hold words."""
        ...

    @property
    def key(self) -> str:
        """The key of the item, such as REQ-003."""
        ...

    @property
    def content(self) -> Mapping[str, object]:
        """The fields of the item."""
        ...


@dataclass(frozen=True, slots=True, kw_only=True)
class ItemSearchQuery:
    """What to look for: the words as a person or a model typed them, and the kinds to search in;
    None searches every kind."""

    text: str
    kinds: frozenset[ItemKind] | None = None

    def searches(self, kind: ItemKind) -> bool:
        """Whether an item of the kind is searched."""
        return self.kinds is None or kind in self.kinds


@dataclass(frozen=True, slots=True)
class ItemTextField:
    """One part of an item that a search reads, and how much a match in it counts."""

    name: str
    text: str
    weight: float


@dataclass(frozen=True, slots=True)
class ItemText:
    """The parts of an item that a search reads; `text_id` is the id of the item, as text."""

    text_id: str
    fields: tuple[ItemTextField, ...]


@dataclass(frozen=True, slots=True)
class ItemMatch:
    """An item that holds the words: its id, the part of it that matched best, and the words
    around the match."""

    item_id: ItemId
    matched_field: str
    match_excerpt: str


def searchable_text_of(item: SearchableItem) -> ItemText:
    """The key of the item and the fields of its kind that hold words, each with its weight."""
    return ItemText(str(item.id), searchable_fields_of(item.kind, item.key, item.content))


def searchable_fields_of(
    kind: ItemKind, key: str, content: Mapping[str, object]
) -> tuple[ItemTextField, ...]:
    """The key and the fields of the kind that hold words, each with its weight, for a caller that
    names its items by another id than an item id."""
    layout = layout_of(kind)
    fields = [ItemTextField(KEY_FIELD, key, KEY_WEIGHT)]
    for name in layout.text_fields:
        words = _words_of(content.get(name))
        if words:
            weight = TITLE_WEIGHT if name == layout.title_field else TEXT_FIELD_WEIGHT
            fields.append(ItemTextField(name, words, weight))
    return tuple(fields)


def _words_of(value: object) -> str:
    """The words of a text field, or of a list field one text per line."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return _LIST_SEPARATOR.join(part for part in value if isinstance(part, str))
    return ""
