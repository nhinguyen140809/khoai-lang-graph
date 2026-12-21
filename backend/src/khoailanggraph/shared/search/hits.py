"""Small operations on the documents that a search found."""

from __future__ import annotations

import urllib.parse
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from khoailanggraph.shared.search.contract import SearchHit


def host_of(url: str) -> str:
    """The host that a URL names, without the `www.` in front."""
    return urllib.parse.urlparse(url).netloc.lower().removeprefix("www.")


def unique_hits(hits: Iterable[SearchHit]) -> list[SearchHit]:
    """The hits with a URL, the first one of each."""
    found: dict[str, SearchHit] = {}
    for hit in hits:
        if hit["url"]:
            found.setdefault(hit["url"], hit)
    return list(found.values())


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
