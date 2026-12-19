"""Searches for tests: what they answer is given, and what they were asked is kept."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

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
class FakeScriptedSearch:
    """Answers every search with the same hits, or fails, after some seconds."""

    hits: Sequence[SearchHit] = ()
    failure: Exception | None = None
    takes: float = 0.0
    deadlines: list[float | None] = field(default_factory=list)

    def search(
        self,
        _queries: Sequence[str],
        _options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> list[SearchHit]:
        """The scripted hits."""
        self.deadlines.append(deadline)
        time.sleep(self.takes)
        if self.failure:
            raise self.failure
        return list(self.hits)
