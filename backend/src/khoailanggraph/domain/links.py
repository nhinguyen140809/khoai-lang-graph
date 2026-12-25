"""Trace link rules: which source and target kinds a link type may connect.

The link type table lives in the workflow definition, so every function takes
the `link_types` part of the definition version in use as data — the domain
knows the shape, the definition supplies the names (docs/DATA_SHAPE §8).

Direction: a link always runs from the later item to the earlier one. A pair's
`source` and `target` each name one kind or a list of kinds; the special
target `any` means every kind except a section and `same` means the source
kind itself.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph.shared.types.workflow_kinds import ItemKind, LinkType

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.shared.types.aggregate_ids import ItemId

# The link type that says that its source takes the place of its target.
SUPERSEDES = LinkType("supersedes")

# The kind of an item that groups others under a heading.
SECTION_KIND = ItemKind("section")

# 'any' as a pair source or target means every item kind except a section.
_ANY_KIND = ItemKind("any")
_SAME_KIND = ItemKind("same")


def _kinds(value: object) -> list[ItemKind]:
    """A pair's source or target, always as a list of kind names (`any` and `same` among them)."""
    if isinstance(value, list):
        return [ItemKind(str(kind)) for kind in value]
    return [ItemKind(str(value))]


def is_acyclic(link_type: LinkType, link_types: Mapping[LinkType, Mapping[str, object]]) -> bool:
    """Whether the links of a type must never lead back to the item they start from."""
    return bool(link_types.get(link_type, {}).get("acyclic", False))


def allowed_target_kinds(
    link_type: LinkType,
    source_kind: ItemKind,
    link_types: Mapping[LinkType, Mapping[str, Any]],
    all_item_kinds: Sequence[ItemKind],
) -> set[ItemKind]:
    """The item kinds a `link_type` may point at from a `source_kind`.

    An unknown link type or source kind allows nothing.
    """
    definition = link_types.get(link_type)
    if definition is None:
        return set()
    allowed: set[ItemKind] = set()
    for pair in definition.get("pairs", []):
        sources = _kinds(pair.get("source"))
        source_matches = source_kind in sources or (
            _ANY_KIND in sources and source_kind != SECTION_KIND
        )
        if source_matches:
            for target in _kinds(pair.get("target")):
                if target == _SAME_KIND:
                    allowed.add(source_kind)
                elif target == _ANY_KIND:
                    allowed.update(kind for kind in all_item_kinds if kind != SECTION_KIND)
                else:
                    allowed.add(target)
    return allowed


def link_pair_allowed(
    link_type: LinkType,
    source_kind: ItemKind,
    target_kind: ItemKind,
    link_types: Mapping[LinkType, Mapping[str, Any]],
    all_item_kinds: Sequence[ItemKind],
) -> bool:
    """Whether one link of `link_type` from source_kind to target_kind follows
    the pairs of the definition in use."""
    return target_kind in allowed_target_kinds(link_type, source_kind, link_types, all_item_kinds)


def has_cycle(links: Sequence[tuple[ItemId, ItemId, LinkType]], link_type: LinkType) -> bool:
    """Whether following `link_type` links (source to target) from any item
    reaches that item again.

    `links` holds `(source_id, target_id, link_type)` rows; only the rows of
    the given link type take part, and only the acyclic ones are ever checked.
    """
    graph: dict[ItemId, set[ItemId]] = {}
    for source_id, target_id, row_type in links:
        if row_type == link_type:
            graph.setdefault(source_id, set()).add(target_id)
    for start in graph:
        seen: set[ItemId] = set()
        stack = list(graph.get(start, ()))
        while stack:
            node = stack.pop()
            if node == start:
                return True
            if node in seen:
                continue
            seen.add(node)
            stack.extend(graph.get(node, ()))
    return False
