"""Small operations on the documents that a search found."""

from __future__ import annotations

import urllib.parse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from khoailanggraph.shared.search.contract import SearchHit


# The usual constant of the method: it keeps the first ranks from outweighing all others.
_RANK_OFFSET = 60
_WORDS_OF_OWN_TITLE = 5


def host_of(url: str) -> str:
    """The host that a URL names, without the `www.` in front."""
    return urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")


def fused(rankings: Iterable[Sequence[SearchHit]]) -> list[SearchHit]:
    """One ranking out of several, by reciprocal rank fusion: a hit scores more the higher it
    stands and the more rankings have it. The scores of the sources cannot be compared, their
    orders can. A document counts once, with the hit of the first ranking that has it."""
    found: dict[str, SearchHit] = {}
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, hit in enumerate(ranking, start=1):
            if hit["url"]:
                document = _document_of(hit)
                found.setdefault(document, hit)
                scores[document] = scores.get(document, 0.0) + 1 / (_RANK_OFFSET + rank)
    return [found[document] for document in sorted(found, key=scores.__getitem__, reverse=True)]


def _document_of(hit: SearchHit) -> str:
    """What tells a document from the others: a long title, since a paper has many addresses, or
    the URL when the title is too short to be its own."""
    title = hit["title"].casefold().split()
    return " ".join(title) if len(title) >= _WORDS_OF_OWN_TITLE else hit["url"]


def filter_by_domain(
    hits: Iterable[SearchHit], allowed: Sequence[str] = (), blocked: Sequence[str] = ()
) -> list[SearchHit]:
    """The hits whose host is in `allowed` (when given) and not in `blocked`.

    A domain matches its own host and every sub-domain, so `reddit.com` keeps `old.reddit.com`.
    """

    def matches(host: str, domains: Sequence[str]) -> bool:
        names = (domain.lower().removeprefix("www.") for domain in domains)
        return any(host == name or host.endswith("." + name) for name in names)

    return [
        hit
        for hit in hits
        if (not allowed or matches(host_of(hit["url"]), allowed))
        and not matches(host_of(hit["url"]), blocked)
    ]
