"""The search of one source: its queries one after the other."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta
from http.client import HTTPException
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.shared.search.hits import unique_hits

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.shared.search.contract import SearchEngine, SearchHit, SearchOptions

logger = structlog.get_logger(__name__)

# What a request can fail with: `OSError` holds the errors of urllib, a timeout and a lost
# connection, `HTTPException` an answer that breaks off, `ValueError` an answer that is not what
# the source promises.
REQUEST_FAILURES = (OSError, HTTPException, ValueError)


@dataclass(frozen=True)
class EngineSearch:
    """Asks one source every query, with a pause between two, and keeps each URL once."""

    engine: SearchEngine
    pause: timedelta = timedelta(0)
    # Whether a query that fails is skipped. Otherwise the failure ends the search.
    skips_failures: bool = False
    sleep: Callable[[float], None] = time.sleep

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> list[SearchHit]:
        """The documents of every query, in the order of the queries."""
        hits: list[SearchHit] = []
        for index, query in enumerate(query for query in queries if query.strip()):
            if index:
                self.sleep(self.pause.total_seconds())
            if deadline is not None and time.monotonic() >= deadline:
                break
            hits.extend(self._find(query, options or {}, deadline))
        return unique_hits(hits)

    def _find(self, query: str, options: SearchOptions, deadline: float | None) -> list[SearchHit]:
        try:
            return self.engine.find(query, options, deadline)
        except REQUEST_FAILURES as error:
            if not self.skips_failures:
                raise
            # The message of the error may hold the URL, and a URL may hold a key.
            logger.warning(
                "search_query_skipped",
                engine=type(self.engine).__name__,
                error=type(error).__name__,
            )
            return []
