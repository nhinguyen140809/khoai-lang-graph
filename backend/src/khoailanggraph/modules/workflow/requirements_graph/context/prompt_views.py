"""Prompt-view rendering of items (DATA_SHAPE §9: prompt view).

The same item has two renderings: the UI view shows everything, the prompt
view shows the key, the content fields in the order of the canonical schema,
and the outgoing trace links as lists of target keys (one field per link
type). Items are listed sorted by key, so the same items always render to
the same text — the fixed prefix of a run stays identical for the prompt
cache of the provider.
"""

from __future__ import annotations

import json
import operator
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.registry import schema_dict
from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import layout_of
from khoailanggraph.shared.agents.context import SectionChunk
from khoailanggraph.shared.ids.numbered_keys import nested_number

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.shared.kernel.workflow_kinds import EntryKind


def _ordered_content(kind: EntryKind, content: dict[str, object]) -> dict[str, object]:
    """The content fields in the order of the canonical schema file."""
    ordered: dict[str, object] = {}
    for field in dict(schema_dict(kind)).get("properties", {}):
        if field in content:
            ordered[field] = content[field]
    for field, value in content.items():
        if field not in ordered:
            ordered[field] = value
    return ordered


def prompt_view(item: ItemRecord) -> dict[str, object]:
    """One item in prompt-view form: key, content, outgoing links."""
    view: dict[str, object] = {"key": item["key"]}
    view.update(_ordered_content(item["kind"], dict(item["content"])))
    for link in item["links"]:
        view.setdefault(link["link_type"], link["targets"])
    return view


def prompt_views(items: list[ItemRecord]) -> str:
    """Every item of one list as one JSON object per line, sorted by key."""
    return "\n".join(chunk.text for chunk in prompt_view_chunks(items))


def prompt_view_chunks(items: list[ItemRecord]) -> list[SectionChunk]:
    """Every item of one list as one JSON object, sorted by key: one chunk each, with the key and
    the title of the item, so that a section too long to show whole can list them."""
    return [
        SectionChunk(_json_line(item), item["key"], item_title(item))
        for item in sorted(items, key=operator.itemgetter("key"))
    ]


def _json_line(item: ItemRecord) -> str:
    return json.dumps(prompt_view(item), ensure_ascii=False)


def item_title(item: ItemRecord) -> str:
    """What the item is called: its title field, else its key."""
    title_field = layout_of(item["kind"]).title_field
    value = None if title_field is None else item["content"].get(title_field)
    return value if isinstance(value, str) and value.strip() else item["key"]


def titles_of_keys(items: Sequence[ItemRecord], keys: Sequence[str]) -> list[str]:
    """What the items of `keys` are called, in the order of the keys; a key that no item of
    `items` has is left out."""
    by_key = {item["key"]: item for item in items}
    return [item_title(by_key[key]) for key in dict.fromkeys(keys) if key in by_key]


def summary_lines(items: list[ItemRecord], fields: tuple[str, ...]) -> str:
    """One key-stamped line per item, in the order of the keys."""
    lines: list[str] = []
    for item in sorted(items, key=operator.itemgetter("key")):
        parts = [str(item["content"][field]) for field in fields if field in item["content"]]
        lines.append(f"{item['key']} {' — '.join(parts)}".rstrip())
    return "\n".join(lines)


def transcript_lines(
    persona_key: str,
    items: list[ItemRecord],
    participants: Sequence[Mapping[str, object]] | None = None,
) -> list[str]:
    """Interview messages as `<key> <role>: <content>`, in transcript order.

    `<role>` is the role of the participant who says the message, found in
    `participants` (the transcript's list); without it the persona's key is the
    persona and anything else is the interviewer.

    Each line carries the key the message is stored under, such as `PER-001#4`, so a
    model that cites a line names the message it read, also in the tail of a long
    interview. The order is the position the key names, not the text of the key.
    """
    roles = {str(p["key"]): str(p["role"]) for p in participants or []}

    def role_of(speaker: object) -> str:
        key = str(speaker)
        return roles.get(key, "persona" if key == persona_key else "interviewer")

    ordered = sorted(items, key=lambda item: nested_number(str(item["key"])))
    return [
        f"{entry['key']} {role_of(entry['content']['speaker'])}: {entry['content']['content']}"
        for entry in ordered
    ]


def title_chunks(items: list[ItemRecord]) -> list[SectionChunk]:
    """One line for each item, a chunk of its own: its key, its kind and what it is called. A role
    that reads the items with its tools gets this list instead of the items."""
    return [
        SectionChunk(
            f"{item['key']} {item['kind']}: {item_title(item)}",
            item["key"],
            item_title(item),
        )
        for item in sorted(items, key=lambda item: str(item["key"]))
    ]
