"""The layout of each artifact kind and item kind, derived from the `x-ui-*` keys of its content
schema; other modules read the layout and never the keys."""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.registry import schema_dict

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.shared.types.workflow_kinds import ArtifactKind, ItemKind


@dataclass(frozen=True, slots=True)
class LabeledField:
    """A field of a kind: its name in the content and the title a reader sees."""

    name: str
    title: str


@dataclass(frozen=True, slots=True, kw_only=True)
class KindLayout:
    """The layout of the content of a kind. A field with a role is None when the kind has none."""

    fields: tuple[LabeledField, ...]
    # The field that names an item, shown in its heading instead of among its fields.
    title_field: str | None
    # Whether the content is a conversation, its items the messages.
    is_transcript: bool
    # The field of a message that names who says it.
    role_field: str | None
    # The field of a conversation that lists who takes part in it.
    participants_field: str | None


# The display of a kind whose content is a conversation.
TRANSCRIPT_DISPLAY = "transcript"
# The keys of a schema that the layout comes from.
_PROPERTIES_KEY = "properties"
_TITLE_KEY = "title"
_DISPLAY_KEY = "x-ui-display"
_FIELD_ORDER_KEY = "x-ui-field-order"
_TITLE_FIELD_KEY = "x-ui-title-field"
_ROLE_FIELD_KEY = "x-ui-role-field"
_PARTICIPANTS_FIELD_KEY = "x-ui-participants-field"


def _optional_text(schema: Mapping[str, object], key: str) -> str | None:
    value = schema.get(key)
    return None if value is None else str(value)


@cache
def layout_of(kind: ArtifactKind | ItemKind) -> KindLayout:
    """The layout of a kind, from its canonical schema; the fields keep the order the schema
    gives, or else the order of its properties."""
    schema = schema_dict(kind)
    properties = schema[_PROPERTIES_KEY]
    order = schema.get(_FIELD_ORDER_KEY) or list(properties)
    return KindLayout(
        fields=tuple(
            LabeledField(name, str(properties[name].get(_TITLE_KEY) or name)) for name in order
        ),
        title_field=_optional_text(schema, _TITLE_FIELD_KEY),
        is_transcript=schema.get(_DISPLAY_KEY) == TRANSCRIPT_DISPLAY,
        role_field=_optional_text(schema, _ROLE_FIELD_KEY),
        participants_field=_optional_text(schema, _PARTICIPANTS_FIELD_KEY),
    )
