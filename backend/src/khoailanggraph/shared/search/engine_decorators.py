"""What can be added to any `SearchEngine`, without a change to it."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.contract import SearchEngine

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.shared.search.contract import (
        SearchHit,
        SearchOptions,
    )


_STEM_LENGTH = 4
_SHORTEST_WORD = 4


@dataclass(frozen=True)
class TitleMatchDecorator(SearchEngine):
    """Keeps the documents whose title is about the query, for a source that also finds its words
    scattered over a text on something else."""

    inner: SearchEngine
    # How many words of the query the title must have; all of them when the query is shorter.
    min_words: int

    def find(self, query: str, options: SearchOptions, deadline: float | None) -> list[SearchHit]:
        """The documents with a fitting title."""
        wanted = _stems(query)
        needed = min(self.min_words, len(wanted))
        return [
            hit
            for hit in self.inner.find(query, options, deadline)
            if len(wanted & _stems(hit["title"])) >= needed
        ]


def _stems(text: str) -> set[str]:
    """The start of each longer word, so that `booking` and `booked` count as the same word."""
    words = re.findall(r"\w+", text.casefold())
    return {word[:_STEM_LENGTH] for word in words if len(word) >= _SHORTEST_WORD}


@dataclass(frozen=True)
class ShorterQueryDecorator(SearchEngine):
    """Asks again with the first words only, for a source that wants every word in a document and
    so finds nothing for a long query."""

    inner: SearchEngine
    # How many words the next tries keep, the longest first.
    word_counts: Sequence[int]
    pause: timedelta = timedelta(0)
    sleep: Callable[[float], None] = time.sleep

    def find(self, query: str, options: SearchOptions, deadline: float | None) -> list[SearchHit]:
        """The documents for the longest start of the query that has any."""
        hits = self.inner.find(query, options, deadline)
        words = query.split()
        for count in self.word_counts:
            if hits or (deadline is not None and time.monotonic() >= deadline):
                break
            if count < len(words):
                self.sleep(self.pause.total_seconds())
                hits = self.inner.find(" ".join(words[:count]), options, deadline)
        return hits
