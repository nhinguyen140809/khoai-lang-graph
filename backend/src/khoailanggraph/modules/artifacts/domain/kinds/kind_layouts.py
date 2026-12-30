"""The layout of each artifact kind and item kind, derived from the `x-ui-*` keys of its content
schema; other modules read the layout and never the keys."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.registry import schema_dict
from khoailanggraph.modules.artifacts.domain.content.schema_keys import (
    DISPLAY_KEY,
    FIELD_ORDER_KEY,
    PARTICIPANTS_FIELD_KEY,
    ROLE_FIELD_KEY,
    SEARCH_EXCLUDED_KEY,
    TITLE_FIELD_KEY,
    VALUE_FROM_KEY,
    VALUE_LIST_KEY,
    VALUES_KEY,
)
from khoailanggraph.shared.narrowing import text_or_none

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


@dataclass(frozen=True, slots=True)
class LabeledField:
    """A field of a kind: its name in the content and the title a reader sees."""

    name: str
    title: str


@dataclass(frozen=True, slots=True, kw_only=True)
class KindLayout:
    """The layout of the content of a kind. A field with a role is None when the kind has none."""

    # What the kind is called, as its schema titles it; its name when the schema gives none.
    title: str
    fields: tuple[LabeledField, ...]
    # The field that names an item, shown in its heading instead of among its fields.
    title_field: str | None
    # Whether the content is a conversation, its items the messages.
    is_transcript: bool
    # The field of a message that names who says it.
    role_field: str | None
    # The field of a conversation that lists who takes part in it.
    participants_field: str | None
    # The fields that hold words that someone wrote, in the order of `fields`: a text or a list of
    # texts that takes no fixed value and that a search of the items reads.
    text_fields: tuple[str, ...] = ()


# The display of a kind whose content is a conversation.
TRANSCRIPT_DISPLAY = "transcript"
# The keys of JSON Schema that the layout comes from, beside those of `schema_keys`.
_PROPERTIES_KEY = "properties"
_TITLE_KEY = "title"
_DESCRIPTION_KEY = "description"
_TYPE_KEY = "type"
_ITEMS_KEY = "items"
_ENUM_KEY = "enum"
_STRING_TYPE = "string"
_ARRAY_TYPE = "array"
# The keys that give a field fixed values: codes, not words that someone wrote.
_FIXED_VALUE_KEYS = (_ENUM_KEY, VALUES_KEY, VALUE_LIST_KEY, VALUE_FROM_KEY)


@cache
def layout_of(kind: ArtifactKind | ItemKind) -> KindLayout:
    """The layout of a kind, from its canonical schema; the fields keep the order the schema
    gives, or else the order of its properties."""
    schema = schema_dict(kind)
    properties = schema[_PROPERTIES_KEY]
    order = schema.get(FIELD_ORDER_KEY) or list(properties)
    return KindLayout(
        title=str(schema.get(_TITLE_KEY) or kind),
        fields=tuple(
            LabeledField(name, str(properties[name].get(_TITLE_KEY) or name)) for name in order
        ),
        title_field=text_or_none(schema.get(TITLE_FIELD_KEY)),
        is_transcript=schema.get(DISPLAY_KEY) == TRANSCRIPT_DISPLAY,
        role_field=text_or_none(schema.get(ROLE_FIELD_KEY)),
        participants_field=text_or_none(schema.get(PARTICIPANTS_FIELD_KEY)),
        text_fields=tuple(name for name in order if _holds_words(properties[name])),
    )


def _holds_words(field: Mapping[str, object]) -> bool:
    """Whether a field of a schema holds words that someone wrote: a text or a list of texts,
    without fixed values, and not left out of the search."""
    if field.get(SEARCH_EXCLUDED_KEY) is True or any(key in field for key in _FIXED_VALUE_KEYS):
        return False
    items = field.get(_ITEMS_KEY)
    if _is_type(field, _ARRAY_TYPE) and isinstance(items, dict):
        return _is_type(items, _STRING_TYPE) and _ENUM_KEY not in items
    return _is_type(field, _STRING_TYPE)


def _is_type(field: Mapping[str, object], type_name: str) -> bool:
    """Whether the field has the type, alone or beside null."""
    declared = field.get(_TYPE_KEY)
    return declared == type_name or (isinstance(declared, list) and type_name in declared)


@cache
def value_meanings(kind: ArtifactKind | ItemKind, field: str) -> Mapping[str, str]:
    """What each fixed value of a field of a kind means, by the value, as its schema says it."""
    values = schema_dict(kind)[_PROPERTIES_KEY][field].get(VALUES_KEY, {})
    return {value: str(entry[_DESCRIPTION_KEY]) for value, entry in values.items()}
