"""What the changes of a set do to the items, by key: for the agent that made them and the trace."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ItemAdded,
    ItemChanged,
    ItemDeleted,
    ItemSuperseded,
    LinkAdded,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.artifacts.domain.change_sets.changes import Change
    from khoailanggraph.modules.artifacts.domain.staged_entries import StagedEntryLookup


@dataclass(frozen=True)
class ChangeSummary:
    """The keys of the items that the changes add, change, supersede and delete, each once, and
    how many links they add."""

    added: tuple[str, ...]
    changed: tuple[str, ...]
    superseded: tuple[str, ...]
    deleted: tuple[str, ...]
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
    deleted = [change.item.key for change in changes if isinstance(change, ItemDeleted)]
    # A link that says again what an earlier one of the changes said takes its place.
    links = [change.link for change in changes if isinstance(change, LinkAdded)]
    kept = [
        link
        for at, link in enumerate(links)
        if not any(link.replaces(later) for later in links[at + 1 :])
    ]
    return ChangeSummary(
        tuple(dict.fromkeys(added)),
        tuple(dict.fromkeys(changed)),
        tuple(dict.fromkeys(superseded)),
        tuple(dict.fromkeys(deleted)),
        len(kept),
    )
