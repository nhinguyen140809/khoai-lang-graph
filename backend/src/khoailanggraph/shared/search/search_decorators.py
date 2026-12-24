"""What can be added to any `DocumentSearch`, without a change to it."""

from __future__ import annotations

import time
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.contract import DocumentSearch, SearchResult
from khoailanggraph.shared.search.engine_search import REQUEST_FAILURES
from khoailanggraph.shared.search.hits import filter_by_domain

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.search.contract import (
        PageReader,
        SearchHit,
        SearchOptions,
    )


@dataclass(frozen=True)
class DomainFilterDecorator(DocumentSearch):
    """Applies the domains of the options to the hits, for a source that cannot do it itself."""

    inner: DocumentSearch

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The hits of the inner search from the domains that the options allow."""
        result = self.inner.search(queries, options, deadline=deadline)
        wanted = options or {}
        kept = filter_by_domain(
            result.hits, wanted.get("allowed_domains", ()), wanted.get("blocked_domains", ())
        )
        return replace(result, hits=kept)


@dataclass(frozen=True)
class SitesDecorator(DocumentSearch):
    """Searches only the sites that the caller prefers, or else the suggested ones. It is meant to
    run next to a search of the whole web, so that a site is a hint and never a limit."""

    inner: DocumentSearch
    suggested: Sequence[str] = ()

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The hits of those sites; nothing is asked when there is no site."""
        wanted: SearchOptions = {**(options or {})}
        sites = wanted.pop("preferred_domains", ()) or self.suggested
        if not sites:
            return SearchResult([])
        return self.inner.search(queries, {**wanted, "allowed_domains": sites}, deadline=deadline)


@dataclass(frozen=True)
class FixedOptionsDecorator(DocumentSearch):
    """Searches with some options that the caller does not choose."""

    inner: DocumentSearch
    fixed: SearchOptions

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The hits of the inner search with these options over those of the caller."""
        wanted: SearchOptions = {**(options or {}), **self.fixed}
        return self.inner.search(queries, wanted, deadline=deadline)


@dataclass(frozen=True)
class QueryWordsDecorator(DocumentSearch):
    """Adds the words that a kind of document usually carries to each query without any of them."""

    inner: DocumentSearch
    words: str

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The hits for the longer queries."""
        return self.inner.search([*map(self._aimed, queries)], options, deadline=deadline)

    def _aimed(self, query: str) -> str:
        said = set(query.lower().split())
        return f"{query} {self.words}" if said.isdisjoint(self.words.split()) else query


@dataclass(frozen=True)
class PageTextDecorator(DocumentSearch):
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
    ) -> SearchResult:
        """The hits of the inner search. A page that cannot be read leaves its hit as it is."""
        result = self.inner.search(queries, options, deadline=deadline)
        read = [self._with_page_text(hit, deadline) for hit in result.hits[: self.max_pages]]
        return replace(result, hits=[*read, *result.hits[self.max_pages :]])

    def _with_page_text(self, hit: SearchHit, deadline: float | None) -> SearchHit:
        if self.enough_chars is not None and len(hit["text"]) >= self.enough_chars:
            return hit
        if deadline is not None and time.monotonic() >= deadline:
            return hit
        try:
            text = self.pages.read_page(hit, deadline)
        except REQUEST_FAILURES:
            return hit
        return {**hit, "text": text or hit["text"]}
