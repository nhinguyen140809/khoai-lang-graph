"""OpenAlex: abstracts of papers. A key is optional and gives a daily budget of its own."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.search.contract import SearchEngine

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions
    from khoailanggraph.shared.search.http_reader import HttpReader

_URL = "https://api.openalex.org/works"
_FIELDS = "title,publication_year,abstract_inverted_index,doi,id,primary_location"


class _Venue(BaseModel):
    display_name: str | None = None


class _Location(BaseModel):
    source: _Venue | None = None


class _Work(BaseModel):
    id: str | None = None
    doi: str | None = None
    title: str | None = None
    publication_year: int | None = None
    primary_location: _Location | None = None
    # OpenAlex gives the abstract as the positions of each word.
    abstract_inverted_index: dict[str, list[int]] | None = None

    def abstract(self) -> str:
        """The words of the abstract in their order."""
        index = self.abstract_inverted_index or {}
        words = {place: word for word, places in index.items() for place in places}
        return " ".join(words[place] for place in sorted(words))

    def venue(self) -> str:
        """Where the paper was published."""
        place = self.primary_location and self.primary_location.source
        return (place and place.display_name) or "OpenAlex"


class _Answer(BaseModel):
    results: list[_Work] = []


@dataclass(frozen=True)
class OpenAlexSearchEngine(SearchEngine):
    """Asks OpenAlex for the papers that have an abstract."""

    reader: HttpReader
    user_agent: str
    results_per_query: int
    max_chars: int
    api_key: str | None = field(default=None, repr=False)

    def find(
        self,
        query: str,
        options: SearchOptions,  # noqa: ARG002 - the options are about web pages
        deadline: float | None,
    ) -> list[SearchHit]:
        """The papers for one query, each with its abstract."""
        params: dict[str, str | int] = {
            "search": query,
            "filter": "has_abstract:true",
            "per-page": self.results_per_query,
            "select": _FIELDS,
        }
        if self.api_key:
            params["api_key"] = self.api_key
        body = self.reader.get(_URL, params, user_agent=self.user_agent, deadline=deadline)
        return [
            {
                "title": work.title or "",
                "url": work.doi or work.id or "",
                "publisher": work.venue(),
                "year": str(work.publication_year or ""),
                "text": abstract[: self.max_chars],
            }
            for work in _Answer.model_validate_json(body).results
            if (abstract := work.abstract())
        ]
