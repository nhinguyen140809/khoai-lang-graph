"""Searches for tests: what they answer is given, and what they were asked is kept."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.contract import DocumentSearch, SearchResult

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions


def hit(url: str, text: str = "") -> SearchHit:
    """A hit of which only the URL and the text matter."""
    return {"title": "", "url": url, "publisher": "", "year": "", "text": text}


def urls(hits: Sequence[SearchHit]) -> list[str]:
    """The URL of each hit, in order."""
    return [found["url"] for found in hits]


@dataclass
class FakeScriptedSearch(DocumentSearch):
    """Answers every search with the same hits, after some seconds."""

    hits: Sequence[SearchHit] = ()
    failed: tuple[str, ...] = ()
    takes: float = 0.0
    deadlines: list[float | None] = field(default_factory=list)
    asked: list[tuple[list[str], SearchOptions]] = field(default_factory=list)

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The scripted hits."""
        self.deadlines.append(deadline)
        self.asked.append((list(queries), options or {}))
        time.sleep(self.takes)
        return SearchResult(list(self.hits), self.failed)
