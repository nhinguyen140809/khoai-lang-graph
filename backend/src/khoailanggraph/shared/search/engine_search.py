"""The search of one source: its queries one after the other."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import timedelta
from http.client import HTTPException
from typing import TYPE_CHECKING
from urllib.error import HTTPError

import structlog

from khoailanggraph.shared.search.contract import DocumentSearch, SearchResult
from khoailanggraph.shared.search.hits import fused

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.shared.search.contract import SearchEngine, SearchHit, SearchOptions

logger = structlog.get_logger(__name__)

# What a request can fail with: `OSError` holds the errors of urllib, a timeout and a lost
# connection, `HTTPException` an answer that breaks off, `ValueError` an answer that is not what
# the source promises.
REQUEST_FAILURES = (OSError, HTTPException, ValueError)


@dataclass(frozen=True)
class EngineSearch(DocumentSearch):
    """Asks one source every query, with a pause between two. A query that fails is skipped, and
    the result names the source."""

    name: str
    engine: SearchEngine
    pause: timedelta = timedelta(0)
    sleep: Callable[[float], None] = time.sleep

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The documents of every query, ranked together."""
        rankings: list[list[SearchHit]] = []
        failed = False
        for index, query in enumerate(query for query in queries if query.strip()):
            if index:
                self.sleep(self.pause.total_seconds())
            if deadline is not None and time.monotonic() >= deadline:
                break
            try:
                rankings.append(self.engine.find(query, options or {}, deadline))
            except REQUEST_FAILURES as error:
                failed = True
                # The message of the error may hold the URL, and a URL may hold a key, so only the
                # type and the HTTP status are kept: the status tells a spent quota (432 at
                # Tavily) from a refused or a broken request.
                logger.warning(
                    "search_query_failed",
                    source=self.name,
                    error=type(error).__name__,
                    status=error.code if isinstance(error, HTTPError) else None,
                )
        return SearchResult(fused(rankings), (self.name,) if failed else ())
