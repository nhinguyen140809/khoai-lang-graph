"""Several searches used as one: the first that answers, all side by side, or one by route."""

from __future__ import annotations

import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.observability.tracing import in_current_context
from khoailanggraph.shared.search.contract import DocumentSearch, SearchResult
from khoailanggraph.shared.search.hits import fused

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence
    from datetime import timedelta

    from khoailanggraph.shared.search.contract import SearchOptions


def named_route(_queries: Sequence[str], options: SearchOptions) -> str:
    """The route that the options name."""
    return options.get("route", "")


@dataclass(frozen=True)
class RoutedSearch(DocumentSearch):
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
class FallbackSearch(DocumentSearch):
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
class TimedSearch:
    """One of the searches that run side by side, with its times counted from their start."""

    name: str
    search: DocumentSearch
    # After this the search starts no new request.
    ask: timedelta
    # The result is waited for until then; a search that is later counts as failed.
    wait: timedelta


@dataclass(frozen=True)
class MergedSearch(DocumentSearch):
    """Runs its searches side by side and ranks their hits together."""

    searches: Sequence[TimedSearch]

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The hits of every search that answered in time."""
        started = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=len(self.searches))
        answers = [
            pool.submit(
                in_current_context(timed.search.search),
                queries,
                options,
                deadline=_stop(timed, started, deadline),
            )
            for timed in self.searches
        ]
        # A search that is late ends on its own; the merged search does not wait for it.
        pool.shutdown(wait=False)
        results = [
            _result_of(timed, answer, started)
            for timed, answer in zip(self.searches, answers, strict=True)
        ]
        return SearchResult(
            fused(result.hits for result in results),
            _unique(name for result in results for name in result.failed),
        )


def _stop(timed: TimedSearch, started: float, deadline: float | None) -> float:
    """When a search stops asking: its own time, or the deadline of the merged one if sooner."""
    own = started + timed.ask.total_seconds()
    return own if deadline is None else min(own, deadline)


def _result_of(timed: TimedSearch, answer: Future[SearchResult], started: float) -> SearchResult:
    left = max(started + timed.wait.total_seconds() - time.monotonic(), 0.0)
    try:
        return answer.result(timeout=left)
    except FutureTimeout:
        return SearchResult([], (timed.name,))


def _unique(names: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(names))
