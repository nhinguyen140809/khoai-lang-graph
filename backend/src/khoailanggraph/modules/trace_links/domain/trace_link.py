"""A trace link between two items, and which links of a project a list keeps."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping
    from uuid import UUID

    from khoailanggraph.shared.types.workflow_kinds import LinkType


@dataclass(frozen=True, slots=True)
class TraceLink:
    """A current trace link, from the later item to the earlier one, made while the target had
    `target_version`."""

    id: str
    source_item_id: str
    target_item_id: str
    link_type: LinkType
    target_version: int
    source_quote: str | None = None
    target_quote: str | None = None
    note: str | None = None


@dataclass(frozen=True, slots=True)
class LinkFilter:
    """The links of a project that a list keeps: of one type, from one item, to one item, or all."""

    link_type: LinkType | None = None
    source_item_id: UUID | None = None
    target_item_id: UUID | None = None


def live_links_in_order(
    links: Iterable[TraceLink], item_keys: Mapping[str, str]
) -> list[TraceLink]:
    """The links whose two ends are among the live items of `item_keys`, by source key, type,
    target key and id."""
    live = [
        link
        for link in links
        if link.source_item_id in item_keys and link.target_item_id in item_keys
    ]
    return sorted(
        live,
        key=lambda link: (
            item_keys[link.source_item_id],
            link.link_type,
            item_keys[link.target_item_id],
            link.id,
        ),
    )
