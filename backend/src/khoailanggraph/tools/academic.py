# ruff: noqa: S310 - every urlopen in this module targets one of the fixed
# https endpoints above; the audited risk (file:/custom schemes) cannot occur.
"""The academic part of the research search: paper abstracts from OpenAlex and arXiv.

Both sources need no sign-up (an OpenAlex key only gives its own daily budget). A failing
source contributes nothing, and no request starts after the deadline of the search.
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

_OPENALEX_URL = "https://api.openalex.org/works"
_OPENALEX_FIELDS = "title,publication_year,abstract_inverted_index,doi,id,primary_location"
_ARXIV_URL = "https://export.arxiv.org/api/query"
_ARXIV_DELAY_S = 3.0  # arXiv asks for at most one request every three seconds
_ATOM = "{http://www.w3.org/2005/Atom}"
_ACADEMIC_HITS_PER_QUERY = 3
_ACADEMIC_REQUEST_S = 10.0
_ABSTRACT_LIMIT = 3000
_ACADEMIC_AGENT = "khoailanggraph-research/0.1 (capstone student project)"


def _abstract_of(inverted: Mapping[str, Sequence[int]] | None) -> str:
    """The abstract text of an OpenAlex work, rebuilt from its inverted index."""
    if not inverted:
        return ""
    words = {pos: word for word, positions in inverted.items() for pos in positions}
    return " ".join(words[pos] for pos in sorted(words))[:_ABSTRACT_LIMIT]


def _spent(deadline: float | None) -> bool:
    return deadline is not None and time.monotonic() >= deadline


def openalex_research_search(
    queries: Sequence[str], *, api_key: str | None = None, deadline: float | None = None
) -> list[dict[str, Any]]:
    """Paper abstracts from OpenAlex, a few per query, works without abstract skipped.

    Works without a key on a small daily budget shared by the network; the free
    `OPENALEX_API_KEY` gives its own budget. Any network failure yields no hits, and
    no new request starts after the `deadline` (a time.monotonic() value).
    """
    hits: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for query in queries:
        if _spent(deadline):
            break
        params = {
            "search": str(query),
            "filter": "has_abstract:true",
            "per-page": _ACADEMIC_HITS_PER_QUERY,
            "select": _OPENALEX_FIELDS,
        }
        if api_key:
            params["api_key"] = api_key
        request = urllib.request.Request(
            f"{_OPENALEX_URL}?{urllib.parse.urlencode(params)}",
            headers={"User-Agent": _ACADEMIC_AGENT},
        )
        try:
            with urllib.request.urlopen(request, timeout=_ACADEMIC_REQUEST_S) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError):
            continue
        for work in payload.get("results", []):
            url = str(work.get("doi") or work.get("id") or "")
            text = _abstract_of(work.get("abstract_inverted_index"))
            if not url or not text or url in seen_urls:
                continue
            seen_urls.add(url)
            source = (work.get("primary_location") or {}).get("source") or {}
            hits.append(
                {
                    "title": str(work.get("title") or ""),
                    "url": url,
                    "publisher": str(source.get("display_name") or "OpenAlex"),
                    "year": str(work.get("publication_year") or ""),
                    "text": text,
                }
            )
    return hits


def parse_arxiv_atom(feed: str) -> list[dict[str, Any]]:
    """The hits of one arXiv Atom feed: title, abstract page, year, abstract."""
    try:
        root = ET.fromstring(feed)  # noqa: S314 - the feed comes from the fixed arXiv endpoint
    except ET.ParseError:
        return []
    hits: list[dict[str, Any]] = []
    for entry in root.findall(f"{_ATOM}entry"):
        url = (entry.findtext(f"{_ATOM}id") or "").strip()
        text = " ".join((entry.findtext(f"{_ATOM}summary") or "").split())[:_ABSTRACT_LIMIT]
        if not url or not text:
            continue
        hits.append(
            {
                "title": " ".join((entry.findtext(f"{_ATOM}title") or "").split()),
                "url": url,
                "publisher": "arxiv.org",
                "year": (entry.findtext(f"{_ATOM}published") or "")[:4],
                "text": text,
            }
        )
    return hits


def arxiv_research_search(
    queries: Sequence[str], *, deadline: float | None = None
) -> list[dict[str, Any]]:
    """Paper abstracts from arXiv, a few per query, every keyword required."""
    hits: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    for index, query in enumerate(queries):
        words = str(query).split()
        if not words:
            continue
        if index:
            time.sleep(_ARXIV_DELAY_S)
        if _spent(deadline):
            break
        params = urllib.parse.urlencode(
            {
                "search_query": " AND ".join(f"all:{word}" for word in words),
                "max_results": _ACADEMIC_HITS_PER_QUERY,
            }
        )
        request = urllib.request.Request(
            f"{_ARXIV_URL}?{params}", headers={"User-Agent": _ACADEMIC_AGENT}
        )
        try:
            with urllib.request.urlopen(request, timeout=_ACADEMIC_REQUEST_S) as response:
                feed = response.read().decode("utf-8", errors="replace")
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError):
            continue
        for hit in parse_arxiv_atom(feed):
            if hit["url"] not in seen_urls:
                seen_urls.add(hit["url"])
                hits.append(hit)
    return hits


def academic_research_search(
    queries: Sequence[str],
    *,
    openalex_api_key: str | None = None,
    deadline: float | None = None,
) -> list[dict[str, Any]]:
    """The paper abstracts of every academic source for one set of queries.

    The sources run side by side (arXiv spaces its own requests), so the slow
    one does not hold the other back.
    """
    pool = ThreadPoolExecutor(max_workers=2)
    openalex = pool.submit(
        openalex_research_search, queries, api_key=openalex_api_key, deadline=deadline
    )
    arxiv = pool.submit(arxiv_research_search, queries, deadline=deadline)
    pool.shutdown(wait=True)
    return [*openalex.result(), *arxiv.result()]
