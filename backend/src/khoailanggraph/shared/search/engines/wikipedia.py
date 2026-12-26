"""Wikipedia: the search and the page texts of the MediaWiki API, without a key."""

from __future__ import annotations

import urllib.parse
from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.search.contract import PageReader, SearchEngine
from khoailanggraph.shared.texts.html_text import strip_tags
from khoailanggraph.shared.texts.plain_text import collapse_whitespace

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions
    from khoailanggraph.shared.search.http_reader import HttpReader

_API = "https://en.wikipedia.org/w/api.php"
_PAGES = "https://en.wikipedia.org/wiki/"


class _Result(BaseModel):
    title: str = ""
    snippet: str = ""


class _Results(BaseModel):
    search: list[_Result] = []


class _SearchAnswer(BaseModel):
    query: _Results = _Results()


class _Page(BaseModel):
    extract: str = ""


class _Pages(BaseModel):
    pages: dict[str, _Page] = {}


class _PageAnswer(BaseModel):
    query: _Pages = _Pages()


@dataclass(frozen=True)
class WikipediaSearchEngine(SearchEngine):
    """Asks the search of the English Wikipedia, which answers with titles and snippets."""

    reader: HttpReader
    user_agent: str
    results_per_query: int

    def find(
        self,
        query: str,
        options: SearchOptions,  # noqa: ARG002 - the API takes no option
        deadline: float | None,
    ) -> list[SearchHit]:
        """The pages for one query."""
        params: dict[str, str | int] = {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "srlimit": self.results_per_query,
            "format": "json",
        }
        body = self.reader.get(_API, params, user_agent=self.user_agent, deadline=deadline)
        return [
            {
                "title": result.title,
                "url": _PAGES + urllib.parse.quote(result.title.replace(" ", "_")),
                "publisher": "en.wikipedia.org",
                "year": "",
                "text": strip_tags(result.snippet),
            }
            for result in _SearchAnswer.model_validate_json(body).query.search
            if result.title
        ]


@dataclass(frozen=True)
class WikipediaPageReader(PageReader):
    """Reads the plain text of a page of Wikipedia, found by the title of the hit."""

    reader: HttpReader
    user_agent: str
    max_chars: int

    def read_page(self, hit: SearchHit, deadline: float | None) -> str:
        """The start of the text of the page."""
        params: dict[str, str | int] = {
            "action": "query",
            "prop": "extracts",
            "explaintext": 1,
            "exintro": 0,
            "titles": hit["title"],
            "format": "json",
        }
        body = self.reader.get(_API, params, user_agent=self.user_agent, deadline=deadline)
        pages = _PageAnswer.model_validate_json(body).query.pages.values()
        text = next((page.extract for page in pages if page.extract), "")
        return collapse_whitespace(text)[: self.max_chars]
