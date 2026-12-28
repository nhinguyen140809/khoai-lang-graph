"""Taking back an item that a change set added, before anything of it is saved."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ItemAdded,
    ItemChanged,
    ItemDeleted,
    ItemMoved,
    ItemSuperseded,
    LinkAdded,
)
from khoailanggraph.modules.artifacts.domain.kinds.links import SUPERSEDES

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.artifacts.domain.change_sets.changes import Change
    from khoailanggraph.shared.kernel.aggregate_ids import ItemId


def may_withdraw(changes: Sequence[Change], item_id: ItemId) -> bool:
    """Whether the changes added the item and nothing else of them rests on it: no link of
    another item points to it, and it took the place of no item. An item that holds items is
    checked by the caller."""
    added = any(isinstance(change, ItemAdded) and change.item.id == item_id for change in changes)
    links = [change.link for change in changes if isinstance(change, LinkAdded)]
    linked_to = any(link.target_id == item_id for link in links)
    replaces = any(link.source_id == item_id and link.link_type == SUPERSEDES for link in links)
    return added and not linked_to and not replaces


def without_item(changes: Sequence[Change], item_id: ItemId) -> list[Change]:
    """The changes without the addition of the item, its later changes and the links from it."""
    return [change for change in changes if not _is_about(change, item_id)]


def _is_about(change: Change, item_id: ItemId) -> bool:
    if isinstance(change, ItemAdded | ItemDeleted):
        return change.item.id == item_id
    if isinstance(change, ItemChanged | ItemMoved | ItemSuperseded):
        return change.item_id == item_id
    if isinstance(change, LinkAdded):
        return change.link.source_id == item_id
    return False
