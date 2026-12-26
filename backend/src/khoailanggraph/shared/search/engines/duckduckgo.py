"""DuckDuckGo: its HTML page of results, without a key."""

from __future__ import annotations

import html
import re
import urllib.parse
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.contract import PageReader, SearchEngine
from khoailanggraph.shared.search.hits import host_of
from khoailanggraph.shared.texts.html_text import main_text, strip_tags

if TYPE_CHECKING:
    from khoailanggraph.shared.search.contract import SearchHit, SearchOptions
    from khoailanggraph.shared.search.http_reader import HttpReader

_URL = "https://html.duckduckgo.com/html/"
_OWN_HOST = "duckduckgo.com"
# The page answers a browser only.
_BROWSER = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_RESULT = re.compile(
    r'<a[^>]*class="[^"]*\bresult__a\b[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
    re.DOTALL,
)
_SNIPPET = re.compile(
    r'<a[^>]*class="[^"]*\bresult__snippet\b[^"]*"[^>]*>(.*?)</a>',
    re.DOTALL,
)
# The class of the row of an ad, which stands this close in front of its link.
_AD_ROW = "result--ad"
_AD_ROW_DISTANCE = 400
_REDIRECT_PARAMETER = "uddg="
# In the page that asks a caller to show that it is a person, which comes instead of results.
_BOT_CHECK = "anomaly"


@dataclass(frozen=True)
class DuckDuckGoSearchEngine(SearchEngine):
    """Asks DuckDuckGo, which answers with one page of titles and snippets."""

    reader: HttpReader

    def find(
        self,
        query: str,
        options: SearchOptions,  # noqa: ARG002 - the page takes no option
        deadline: float | None,
    ) -> list[SearchHit]:
        """The results of the page for one query."""
        page = self.reader.get(_URL, {"q": query}, user_agent=_BROWSER, deadline=deadline)
        text = page.decode("utf-8", errors="replace")
        hits = results_of(text)
        if not hits and _BOT_CHECK in text:
            msg = "DuckDuckGo asks for a check instead of answering"
            raise ConnectionRefusedError(msg)
        return hits


@dataclass(frozen=True)
class WebPageReader(PageReader):
    """Downloads the page of a hit, up to a size, and keeps the start of its text."""

    reader: HttpReader
    max_bytes: int
    max_chars: int

    def read_page(self, hit: SearchHit, deadline: float | None) -> str:
        """The main text of the page."""
        body = self.reader.get(
            hit["url"], user_agent=_BROWSER, deadline=deadline, limit=self.max_bytes
        )
        return main_text(body.decode("utf-8", errors="replace"))[: self.max_chars]


def results_of(page: str) -> list[SearchHit]:
    """The results of one page: no ads, the address behind each redirect, plain text."""
    hits: list[SearchHit] = []
    for match in _RESULT.finditer(page):
        start, end = match.span()
        if _AD_ROW in page[max(0, start - _AD_ROW_DISTANCE) : start]:
            continue
        url = _address_behind(html.unescape(match.group(1)))
        title = strip_tags(match.group(2))
        if not url or not title or host_of(url) == _OWN_HOST:
            continue
        snippet = _SNIPPET.search(page, end)
        hits.append(
            {
                "title": title,
                "url": url,
                "publisher": host_of(url),
                "year": "",
                "text": strip_tags(snippet.group(1)) if snippet else "",
            }
        )
    return hits


def _address_behind(link: str) -> str:
    """The address that a redirect link of DuckDuckGo leads to, empty for any other link."""
    _, found, rest = link.partition(_REDIRECT_PARAMETER)
    if not found:
        return ""
    try:
        return urllib.parse.unquote(rest.split("&", 1)[0], errors="strict")
    except UnicodeError:
        return ""
