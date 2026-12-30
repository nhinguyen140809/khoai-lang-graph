"""The ranking of the items by the keyword search of the shared code."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.application.item_search import ItemTextRanker
from khoailanggraph.modules.artifacts.domain.item_search import ItemMatch
from khoailanggraph.shared.kernel.aggregate_ids import parse_item_id
from khoailanggraph.shared.texts.keyword_ranking import parse_keyword_query, rank_by_keywords

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.artifacts.domain.item_search import ItemSearchQuery, ItemText


class KeywordItemRanker(ItemTextRanker):
    """The items that hold every word of the query, ranked by BM25 over their fields."""

    def rank(  # noqa: PLR6301 - the method of a port
        self, texts: Sequence[ItemText], query: ItemSearchQuery, *, max_excerpt_chars: int | None
    ) -> list[ItemMatch]:
        """Every text that matches, the best first, with the words around its match; no excerpt
        when `max_excerpt_chars` is None."""
        ranked = rank_by_keywords(
            texts, parse_keyword_query(query.text), max_excerpt_chars=max_excerpt_chars
        )
        return [
            ItemMatch(parse_item_id(text.text_id), text.matched_field, text.match_excerpt)
            for text in ranked
        ]
