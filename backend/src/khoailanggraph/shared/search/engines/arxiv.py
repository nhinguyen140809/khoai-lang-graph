"""arXiv: abstracts of preprints, without a key."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.contract import SearchEngine

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions
    from khoailanggraph.shared.search.http_reader import HttpReader

_URL = "https://export.arxiv.org/api/query"
_ATOM = "{http://www.w3.org/2005/Atom}"
_YEAR_LENGTH = 4


@dataclass(frozen=True)
class ArxivSearchEngine(SearchEngine):
    """Asks arXiv for the papers that hold every word of a query."""

    reader: HttpReader
    user_agent: str
    results_per_query: int
    max_chars: int
    # Only papers of these categories, such as `cs.HC`; empty for all.
    categories: Sequence[str] = ()

    def find(
        self,
        query: str,
        options: SearchOptions,  # noqa: ARG002 - the options are about web pages
        deadline: float | None,
    ) -> list[SearchHit]:
        """The papers for one query, each with its abstract."""
        wanted = " AND ".join(f"all:{word}" for word in query.split())
        if self.categories:
            wanted += f" AND ({' OR '.join(f'cat:{name}' for name in self.categories)})"
        params: dict[str, str | int] = {
            "search_query": wanted,
            "max_results": self.results_per_query,
        }
        body = self.reader.get(_URL, params, user_agent=self.user_agent, deadline=deadline)
        return papers_of(body.decode("utf-8", errors="replace"), self.max_chars)


def papers_of(feed: str, max_chars: int | None = None) -> list[SearchHit]:
    """The papers of one Atom feed that have an abstract."""
    try:
        root = ET.fromstring(feed)  # noqa: S314 - the feed comes from the fixed address of arXiv
    except ET.ParseError as error:
        msg = "arXiv answered with something that is not a feed"
        raise ValueError(msg) from error
    return [
        {
            "title": _text_of(entry, "title"),
            "url": _text_of(entry, "id"),
            "publisher": "arxiv.org",
            "year": _text_of(entry, "published")[:_YEAR_LENGTH],
            "text": abstract[:max_chars],
        }
        for entry in root.findall(f"{_ATOM}entry")
        if (abstract := _text_of(entry, "summary"))
    ]


def _text_of(entry: ET.Element, name: str) -> str:
    return " ".join((entry.findtext(f"{_ATOM}{name}") or "").split())
