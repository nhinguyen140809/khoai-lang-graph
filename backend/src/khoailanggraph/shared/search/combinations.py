"""Several searches used as one: the first that answers, or all of them side by side."""

from __future__ import annotations

import time
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.hits import unique_hits

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import timedelta

    from khoailanggraph.shared.search.contract import DocumentSearch, SearchHit, SearchOptions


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
    ) -> list[SearchHit]:
        """The hits of the first search that has any."""
        for candidate in self.searches:
            if hits := candidate.search(queries, options, deadline=deadline):
                return hits
        return []


@dataclass(frozen=True)
class SearchPart:
    """One of the searches that run side by side, with its times counted from their start."""

    search: DocumentSearch
    # The result is waited for until then.
    wait: timedelta
    # After this the part starts no new request; None is no limit of its own.
    ask: timedelta | None = None
    # Whether the whole search fails with this part. Otherwise it goes on without it.
    is_required: bool = False


@dataclass(frozen=True)
class MergedSearch:
    """Runs its parts side by side and joins their hits in the order of the parts."""

    parts: Sequence[SearchPart]

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> list[SearchHit]:
        """The hits of every part that answered in time, each URL once."""
        started = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=len(self.parts))
        answers = [
            pool.submit(
                part.search.search, queries, options, deadline=_stop(part, started, deadline)
            )
            for part in self.parts
        ]
        # A part that is late ends on its own; the search does not wait for it.
        pool.shutdown(wait=False)
        return unique_hits(
            hit
            for part, answer in zip(self.parts, answers, strict=True)
            for hit in _hits_of(part, answer, started)
        )


def _stop(part: SearchPart, started: float, deadline: float | None) -> float | None:
    """When a part stops asking: its own time, or the deadline of the whole search if sooner."""
    own = None if part.ask is None else started + part.ask.total_seconds()
    return min((stop for stop in (own, deadline) if stop is not None), default=None)


def _hits_of(part: SearchPart, answer: Future[list[SearchHit]], started: float) -> list[SearchHit]:
    left = max(started + part.wait.total_seconds() - time.monotonic(), 0.0)
    try:
        return answer.result(timeout=left)
    except FutureTimeout:
        if part.is_required:
            raise
        return []
