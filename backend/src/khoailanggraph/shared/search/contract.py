"""What a search for documents takes and answers with, whichever source it reads."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, TypedDict

if TYPE_CHECKING:
    from collections.abc import Sequence


class SearchHit(TypedDict):
    """One document that a search found. A source that does not know a value leaves it empty."""

    title: str
    url: str
    publisher: str
    year: str
    text: str


class SearchOptions(TypedDict, total=False):
    """What a caller may ask of a search besides the queries; a source ignores what it cannot do."""

    # Which route of a routed search to take.
    route: str
    # Sites that are worth a look of their own, next to the rest of the web.
    preferred_domains: Sequence[str]
    # Only pages of these sites.
    allowed_domains: Sequence[str]
    blocked_domains: Sequence[str]
    news: bool


@dataclass(frozen=True)
class SearchResult:
    """What a search found, and the sources that did not answer it."""

    hits: list[SearchHit]
    failed: tuple[str, ...] = ()


class DocumentSearch(Protocol):
    """A search for several queries at once. Every search here can be put inside another one."""

    def search(
        self,
        queries: Sequence[str],
        options: SearchOptions | None = None,
        *,
        deadline: float | None = None,
    ) -> SearchResult:
        """The documents found, the best first and each URL once. No request starts after the
        `deadline`, a time.monotonic() value."""
        ...


class SearchEngine(Protocol):
    """One source, asked one query at a time. It raises what goes wrong."""

    def find(self, query: str, options: SearchOptions, deadline: float | None) -> list[SearchHit]:
        """The documents that the source has for one query."""
        ...


class PageReader(Protocol):
    """Reads the text of the page behind a hit."""

    def read_page(self, hit: SearchHit, deadline: float | None) -> str:
        """The text of the page, empty when it has none."""
        ...
