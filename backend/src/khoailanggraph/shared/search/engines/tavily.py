"""Tavily: a web search API for models, with a key."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.search.contract import SearchEngine
from khoailanggraph.shared.search.hits import host_of

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions
    from khoailanggraph.shared.search.http_reader import HttpReader

_URL = "https://api.tavily.com/search"


class _Result(BaseModel):
    url: str = ""
    title: str | None = None
    content: str | None = None


class _Answer(BaseModel):
    results: list[_Result] = []


@dataclass(frozen=True)
class TavilySearchEngine(SearchEngine):
    """Asks Tavily, which reads the pages itself and applies every option of a search."""

    reader: HttpReader
    api_key: str = field(repr=False)
    results_per_query: int

    def find(self, query: str, options: SearchOptions, deadline: float | None) -> list[SearchHit]:
        """The pages for one query, each with the part of its text that fits the query."""
        answer = _Answer.model_validate_json(
            self.reader.post_json(_URL, self._body(query, options), deadline=deadline)
        )
        return [
            {
                "title": result.title or "",
                "url": result.url,
                "publisher": host_of(result.url),
                "year": "",
                "text": result.content or "",
            }
            for result in answer.results
        ]

    def _body(self, query: str, options: SearchOptions) -> dict[str, object]:
        body: dict[str, object] = {
            "api_key": self.api_key,
            "query": query,
            "search_depth": "basic",
            "max_results": self.results_per_query,
        }
        if allowed := options.get("allowed_domains"):
            body["include_domains"] = list(allowed)
        if blocked := options.get("blocked_domains"):
            body["exclude_domains"] = list(blocked)
        if options.get("news"):
            body["topic"] = "news"
        return body
