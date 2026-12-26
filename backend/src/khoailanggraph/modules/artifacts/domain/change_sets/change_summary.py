"""What the changes of a set do to the items, by key: for the agent that made them and the trace."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ItemAdded,
    ItemChanged,
    ItemSuperseded,
    LinkAdded,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.artifacts.domain.change_sets.changes import Change
    from khoailanggraph.modules.artifacts.domain.staged_entries import StagedEntryLookup


@dataclass(frozen=True)
class ChangeSummary:
    """The keys of the items that the changes add, change and supersede, each once, and how many
    links they add."""

    added: tuple[str, ...]
    changed: tuple[str, ...]
    superseded: tuple[str, ...]
    links_added: int


def summary_of(changes: Sequence[Change], entries: StagedEntryLookup) -> ChangeSummary:
    """The summary of `changes`, with the keys read from the entries that they were made on."""
    added = [change.item.key for change in changes if isinstance(change, ItemAdded)]
    changed = [
        entries.item(change.item_id).key for change in changes if isinstance(change, ItemChanged)
    ]
    superseded = [
        entries.item(change.item_id).key for change in changes if isinstance(change, ItemSuperseded)
    ]
    links = sum(isinstance(change, LinkAdded) for change in changes)
    return ChangeSummary(
        tuple(dict.fromkeys(added)),
        tuple(dict.fromkeys(changed)),
        tuple(dict.fromkeys(superseded)),
        links,
    )
