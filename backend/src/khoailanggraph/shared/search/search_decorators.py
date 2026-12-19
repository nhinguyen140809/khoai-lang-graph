"""What can be added to any `DocumentSearch`, without a change to it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.engine_search import REQUEST_FAILURES
from khoailanggraph.shared.search.hits import filter_by_domain

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.search.contract import (
        DocumentSearch,
        PageReader,
        SearchHit,
        SearchOptions,
    )


@dataclass(frozen=True)
class DomainFilterDecorator:
    """Applies the domains of the options to the hits, for a source that cannot do it itself."""

    inner: DocumentSearch

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> list[SearchHit]:
        """The hits of the inner search from the domains that the options allow."""
        hits = self.inner.search(queries, options, deadline=deadline)
        wanted = options or {}
        return filter_by_domain(
            hits, wanted.get("allowed_domains", ()), wanted.get("blocked_domains", ())
        )


@dataclass(frozen=True)
class PageTextDecorator:
    """Gives the first hits the text of their page, since a snippet is often too short to use."""

    inner: DocumentSearch
    pages: PageReader
    max_pages: int
    # A text of this length is kept without reading the page; None reads the page of each hit.
    enough_chars: int | None = None

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> list[SearchHit]:
        """The hits of the inner search. A page that cannot be read leaves its hit as it is."""
        hits = self.inner.search(queries, options, deadline=deadline)
        return [*map(self._with_page_text, hits[: self.max_pages]), *hits[self.max_pages :]]

    def _with_page_text(self, hit: SearchHit) -> SearchHit:
        if self.enough_chars is not None and len(hit["text"]) >= self.enough_chars:
            return hit
        try:
            text = self.pages.read_page(hit)
        except REQUEST_FAILURES:
            return hit
        return {**hit, "text": text or hit["text"]}
