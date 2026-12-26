"""Hacker News: stories and comments, through the search that Algolia runs for it, without a key."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field

from khoailanggraph.shared.search.contract import SearchEngine
from khoailanggraph.shared.texts.html_text import strip_tags

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions
    from khoailanggraph.shared.search.http_reader import HttpReader

_URL = "https://hn.algolia.com/api/v1/search"
_ITEMS = "https://news.ycombinator.com/item?id="
_YEAR_LENGTH = 4


class _Post(BaseModel):
    id: str = Field(alias="objectID")
    title: str | None = None
    story_title: str | None = None
    story_text: str | None = None
    comment_text: str | None = None
    created_at: str = ""


class _Answer(BaseModel):
    hits: list[_Post] = []


@dataclass(frozen=True)
class HackerNewsSearchEngine(SearchEngine):
    """Asks for the posts that hold every word of a query and have a text of their own."""

    reader: HttpReader
    user_agent: str
    results_per_query: int
    max_chars: int

    def find(
        self,
        query: str,
        options: SearchOptions,  # noqa: ARG002 - the options are about web pages
        deadline: float | None,
    ) -> list[SearchHit]:
        """The posts for one query; a story that is only a link says nothing and is left out."""
        params: dict[str, str | int] = {
            "query": query,
            "tags": "(ask_hn,comment)",
            "hitsPerPage": self.results_per_query,
        }
        body = self.reader.get(_URL, params, user_agent=self.user_agent, deadline=deadline)
        return [
            {
                "title": post.title or post.story_title or "",
                "url": f"{_ITEMS}{post.id}",
                "publisher": "news.ycombinator.com",
                "year": post.created_at[:_YEAR_LENGTH],
                "text": text[: self.max_chars],
            }
            for post in _Answer.model_validate_json(body).hits
            if (text := strip_tags(post.comment_text or post.story_text or ""))
        ]
