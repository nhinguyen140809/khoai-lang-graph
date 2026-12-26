"""Stack Exchange: questions and answers of one of its sites. A key is optional and gives a larger
daily quota. The texts are under CC BY-SA, so a hit always keeps its address."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.search.contract import SearchEngine
from khoailanggraph.shared.texts.html_text import strip_tags

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions
    from khoailanggraph.shared.search.http_reader import HttpReader

_URL = "https://api.stackexchange.com/2.3/search/excerpts"


class _Post(BaseModel):
    title: str = ""
    body: str = ""
    question_id: int
    answer_id: int | None = None
    creation_date: int | None = None


class _Answer(BaseModel):
    items: list[_Post] = []
    # The seconds without a request that the source asks for.
    backoff: int = 0


@dataclass
class StackExchangeSearchEngine(SearchEngine):
    """Asks one site, such as `ux`, for the posts that hold every word of a query."""

    reader: HttpReader
    user_agent: str
    site: str
    results_per_query: int
    max_chars: int
    api_key: str | None = field(default=None, repr=False)
    _rests_until: float = field(default=0.0, init=False, repr=False)

    def find(
        self,
        query: str,
        options: SearchOptions,  # noqa: ARG002 - the options are about web pages
        deadline: float | None,
    ) -> list[SearchHit]:
        """The posts for one query."""
        if time.monotonic() < self._rests_until:
            msg = f"{self.site} asked for a pause between two requests"
            raise ConnectionRefusedError(msg)
        params: dict[str, str | int] = {
            "q": query,
            "site": self.site,
            "pagesize": self.results_per_query,
            "sort": "relevance",
            "order": "desc",
        }
        if self.api_key:
            params["key"] = self.api_key
        body = self.reader.get(_URL, params, user_agent=self.user_agent, deadline=deadline)
        answer = _Answer.model_validate_json(body)
        self._rests_until = time.monotonic() + answer.backoff
        return [self._hit(post) for post in answer.items]

    def _hit(self, post: _Post) -> SearchHit:
        host = f"{self.site}.stackexchange.com"
        path = f"a/{post.answer_id}" if post.answer_id else f"q/{post.question_id}"
        written = post.creation_date
        return {
            "title": strip_tags(post.title),
            "url": f"https://{host}/{path}",
            "publisher": host,
            "year": str(datetime.fromtimestamp(written, UTC).year) if written else "",
            "text": strip_tags(post.body)[: self.max_chars],
        }
