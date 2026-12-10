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
from typing import TYPE_CHECKING, Any

from khoailanggraph.domain.registry import schema_dict

if TYPE_CHECKING:
    from collections.abc import Collection

    from khoailanggraph.agents.requirements_engineering.ports import ItemRecord


def _ordered_content(kind: str, content: dict[str, object]) -> dict[str, object]:
    """The content fields in the order of the canonical schema file."""
    ordered: dict[str, object] = {}
    for field in dict(schema_dict(kind)).get("properties", {}):
        if field in content:
            ordered[field] = content[field]
    for field, value in content.items():
        if field not in ordered:
            ordered[field] = value
    return ordered


def prompt_view(item: ItemRecord) -> dict[str, Any]:
    """One item in prompt-view form: key, content, outgoing links."""
    view: dict[str, Any] = {"key": item["key"]}
    view.update(_ordered_content(item["kind"], dict(item["content"])))
    if item["kind"] == "backlog_item" and item.get("parent"):
        view["epic"] = item["parent"]
    for link in item["links"]:
        view.setdefault(link["link_type"], link["targets"])
    return view


def prompt_views(items: list[ItemRecord]) -> str:
    """Every item of one list as one JSON object per line, sorted by key."""
    lines = [
        json.dumps(prompt_view(item), ensure_ascii=False)
        for item in sorted(items, key=lambda entry: entry["key"])
    ]
    return "\n".join(lines)


def summary_lines(items: list[ItemRecord], fields: tuple[str, ...]) -> str:
    """One key-stamped line per item, in the order of the keys."""
    lines: list[str] = []
    for item in sorted(items, key=lambda entry: entry["key"]):
        parts = [str(item["content"][field]) for field in fields if field in item["content"]]
        lines.append(f"{item['key']} {' — '.join(parts)}".rstrip())
    return "\n".join(lines)


def _message_number(item: ItemRecord) -> int:
    """The position a message key names (`PER-001#12` is 12); 0 for a key without one."""
    _, _, number = str(item["key"]).rpartition("#")
    return int(number) if number.isdigit() else 0


def transcript_lines(
    persona_key: str,
    items: list[ItemRecord],
    participants: list[dict[str, Any]] | None = None,
    new: Collection[str] = (),
) -> list[str]:
    """Interview messages as `<key> <role>: <content>`, in transcript order.

    `<role>` is the role of the participant who says the message, found in
    `participants` (the transcript's list); without it the persona's key is the
    persona and anything else is the interviewer.

    Each line carries the key the message is stored under, such as `PER-001#4`,
    so that a model that cites a line names the message it read. The order is
    the number of the key: sorting the keys as text put `#10` before `#2`, and
    numbering the lines from one gave the tail of a long interview the keys of
    its first messages.

    The messages whose keys are in `new` are marked, for a reader that has seen the others.
    """
    roles = {str(p["key"]): str(p["role"]) for p in participants or []}

    def role_of(speaker: object) -> str:
        key = str(speaker)
        return roles.get(key, "persona" if key == persona_key else "interviewer")

    return [
        f"{entry['key']} {role_of(entry['content']['speaker'])}"
        f"{' (new)' if str(entry['key']) in new else ''}: {entry['content']['content']}"
        for entry in sorted(items, key=_message_number)
    ]
