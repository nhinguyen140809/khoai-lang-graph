"""Several searches used as one: the first that answers, all side by side, or one by route."""

from __future__ import annotations

import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.observability.tracing import in_current_context
from khoailanggraph.shared.search.contract import SearchResult
from khoailanggraph.shared.search.hits import fused

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from datetime import timedelta

    from khoailanggraph.shared.search.contract import DocumentSearch, SearchOptions


def named_route(_queries: Sequence[str], options: SearchOptions) -> str:
    """The route that the options name."""
    return options.get("route", "")


@dataclass(frozen=True)
class RoutedSearch:
    """Sends a search to one of several, chosen by its options or its queries."""

    routes: Mapping[str, DocumentSearch]
    # Serves a search whose route is missing or unknown.
    default: DocumentSearch
    route_of: Callable[[Sequence[str], SearchOptions], str] = named_route

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The result of the chosen search."""
        route = self.routes.get(self.route_of(queries, options or {}), self.default)
        return route.search(queries, options, deadline=deadline)


@dataclass(frozen=True)
class FallbackSearch:
    """Asks its searches in order until one finds something."""

    searches: Sequence[DocumentSearch]

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The hits of the first search that has any, and every source that failed until then."""
        failed: list[str] = []
        for candidate in self.searches:
            result = candidate.search(queries, options, deadline=deadline)
            failed.extend(result.failed)
            if result.hits:
                return SearchResult(result.hits, _unique(failed))
        return SearchResult([], _unique(failed))


@dataclass(frozen=True)
class SearchPart:
    """One of the searches that run side by side, with its times counted from their start."""

    name: str
    search: DocumentSearch
    # After this the part starts no new request.
    ask: timedelta
    # The result is waited for until then; a part that is later counts as failed.
    wait: timedelta


@dataclass(frozen=True)
class MergedSearch:
    """Runs its parts side by side and ranks their hits together."""

    parts: Sequence[SearchPart]

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The hits of every part that answered in time."""
        started = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=len(self.parts))
        answers = [
            pool.submit(
                in_current_context(part.search.search),
                queries,
                options,
                deadline=_stop(part, started, deadline),
            )
            for part in self.parts
        ]
        # A part that is late ends on its own; the search does not wait for it.
        pool.shutdown(wait=False)
        results = [
            _result_of(part, answer, started)
            for part, answer in zip(self.parts, answers, strict=True)
        ]
        return SearchResult(
            fused(result.hits for result in results),
            _unique(name for result in results for name in result.failed),
        )


def _stop(part: SearchPart, started: float, deadline: float | None) -> float:
    """When a part stops asking: its own time, or the deadline of the whole search if sooner."""
    own = started + part.ask.total_seconds()
    return own if deadline is None else min(own, deadline)


def _result_of(part: SearchPart, answer: Future[SearchResult], started: float) -> SearchResult:
    left = max(started + part.wait.total_seconds() - time.monotonic(), 0.0)
    try:
        return answer.result(timeout=left)
    except FutureTimeout:
        return SearchResult([], (part.name,))


def _unique(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(names))
