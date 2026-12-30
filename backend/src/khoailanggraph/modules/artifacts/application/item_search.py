"""The search of the items of a project by their words, the best match first."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.artifacts.domain.item_search import searchable_text_of

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
    from khoailanggraph.modules.artifacts.domain.item_search import (
        ItemMatch,
        ItemSearchQuery,
        ItemText,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class ItemSearchCandidates(Protocol):
    """The live items of a project that may hold the words of a query, by key. An adapter may
    give more items than match, never fewer: the ranker keeps the ones that match."""

    async def candidate_items(
        self, project_id: ProjectId, query: ItemSearchQuery
    ) -> list[ItemEntry]:
        """The items of the kinds of the query that may hold its words, by key."""
        ...


class ItemTextRanker(Protocol):
    """The texts that hold the words of a query, the best first; texts that match as well keep
    the order they came in."""

    def rank(
        self, texts: Sequence[ItemText], query: ItemSearchQuery, *, max_excerpt_chars: int | None
    ) -> list[ItemMatch]:
        """Every text that matches, the best first, with the words around its match; no excerpt
        when `max_excerpt_chars` is None."""
        ...


@dataclass(frozen=True, slots=True)
class FoundItem:
    """An item that holds the words, the part of it that matched best, and the words around the
    match."""

    item: ItemEntry
    matched_field: str
    match_excerpt: str


@dataclass(frozen=True, slots=True)
class FoundItems:
    """The best matches, and how many items match in all."""

    items: tuple[FoundItem, ...]
    match_count: int


class ProjectItemSearch:
    """The items of a project that hold the words of a query, the best first."""

    def __init__(self, candidates: ItemSearchCandidates, ranker: ItemTextRanker) -> None:
        self._candidates = candidates
        self._ranker = ranker

    async def __call__(
        self,
        project_id: ProjectId,
        query: ItemSearchQuery,
        *,
        max_items: int,
        max_excerpt_chars: int,
    ) -> FoundItems:
        """At most `max_items` items, the best first; items that match as well come by key."""
        items = await self._candidates.candidate_items(project_id, query)
        by_id = {str(item.id): item for item in items}
        matches = self._ranker.rank(
            [searchable_text_of(item) for item in items],
            query,
            max_excerpt_chars=max_excerpt_chars,
        )
        found = tuple(
            FoundItem(by_id[str(match.item_id)], match.matched_field, match.match_excerpt)
            for match in matches[:max_items]
        )
        return FoundItems(found, len(matches))
