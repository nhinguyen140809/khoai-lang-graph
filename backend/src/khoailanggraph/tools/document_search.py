"""Builds the document search of a run from the settings: which sources, in which order, with which
limits. A new source is an engine in `shared/search/engines`, added here to the part it belongs to.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.combinations import FallbackSearch, MergedSearch, SearchPart
from khoailanggraph.shared.search.engine_search import EngineSearch
from khoailanggraph.shared.search.engines.arxiv import ArxivSearchEngine
from khoailanggraph.shared.search.engines.duckduckgo import DuckDuckGoSearchEngine, WebPageReader
from khoailanggraph.shared.search.engines.openalex import OpenAlexSearchEngine
from khoailanggraph.shared.search.engines.tavily import TavilySearchEngine
from khoailanggraph.shared.search.engines.wikipedia import (
    WikipediaPageReader,
    WikipediaSearchEngine,
)
from khoailanggraph.shared.search.http_reader import HttpReader
from khoailanggraph.shared.search.search_decorators import DomainFilterDecorator, PageTextDecorator

if TYPE_CHECKING:
    from datetime import timedelta

    from khoailanggraph.settings import Settings
    from khoailanggraph.settings.research import ResearchSettings
    from khoailanggraph.shared.search.contract import DocumentSearch

# How the application names itself to the sources that ask for it.
USER_AGENT = "khoailanggraph-research/0.1 (capstone student project)"


@dataclass(frozen=True)
class SearchTime:
    """How long each part of one search may take, counted from its start."""

    web: timedelta
    # After this, the academic part starts no new request.
    academic: timedelta
    # After this, the search goes on without the academic part.
    academic_end: timedelta


def make_document_search(settings: Settings) -> DocumentSearch:
    """The web search, and next to it the academic one unless it is switched off.

    The web search is Tavily when it has a key, and its failure fails the search: a run says that
    its research failed instead of going on with less. Without a key, the sources that need none are
    asked, and a source that fails counts as one that found nothing.
    """
    research = settings.research
    reader = _reader_of(research)
    web = _tavily(research, reader) if research.tavily_api_key else _keyless(research, reader)
    if not research.academic_search_enabled:
        return web
    # A run refuses a call that outlasts its limit, so the parts work side by side within it.
    time = search_time(settings.runs.tool_timeout, research)
    papers = (
        SearchPart(search, ask=time.academic, wait=time.academic_end)
        for search in _academic(research, reader)
    )
    return MergedSearch([SearchPart(web, wait=time.web, is_required=True), *papers])


def search_time(call_limit: timedelta, research: ResearchSettings) -> SearchTime:
    """Divide the time that a run gives one call of the search between its parts."""
    academic = max(
        call_limit * research.research_academic_ratio, research.research_min_academic_time
    )
    return SearchTime(
        web=max(call_limit - research.research_join_margin, research.research_min_web_time),
        academic=academic,
        academic_end=academic + research.academic_timeout + research.research_last_request_margin,
    )


def _reader_of(research: ResearchSettings) -> HttpReader:
    return HttpReader(
        timeout=research.keyless_timeout,
        max_attempts=research.research_max_attempts,
        retry_delay=research.research_retry_delay,
        max_retry_delay=research.research_retry_max_delay,
        max_retry_after=research.research_max_retry_after,
        min_timeout=research.research_min_request_time,
    )


def _tavily(research: ResearchSettings, reader: HttpReader) -> DocumentSearch:
    engine = TavilySearchEngine(
        reader=replace(reader, timeout=research.tavily_timeout),
        api_key=research.tavily_api_key or "",
        results_per_query=research.tavily_results_per_query,
    )
    return DomainFilterDecorator(EngineSearch(engine))


def _keyless(research: ResearchSettings, reader: HttpReader) -> DocumentSearch:
    """Wikipedia first: its API is fast and steady, while DuckDuckGo slows down a caller that asks
    often. The domains are filtered before the fallback, so that a search for a forum, which
    Wikipedia cannot answer, reaches DuckDuckGo."""
    wikipedia = EngineSearch(
        WikipediaSearchEngine(reader, USER_AGENT, research.wikipedia_results_per_query),
        pause=research.wikipedia_query_delay,
        skips_failures=True,
    )
    duckduckgo = EngineSearch(
        DuckDuckGoSearchEngine(reader), pause=research.duckduckgo_query_delay, skips_failures=True
    )
    max_chars = research.keyless_max_page_chars
    return FallbackSearch(
        [
            PageTextDecorator(
                DomainFilterDecorator(wikipedia),
                pages=WikipediaPageReader(reader, USER_AGENT, max_chars),
                max_pages=research.wikipedia_max_pages,
            ),
            PageTextDecorator(
                DomainFilterDecorator(duckduckgo),
                pages=WebPageReader(reader, research.duckduckgo_max_page_size, max_chars),
                max_pages=research.duckduckgo_max_pages,
                enough_chars=research.duckduckgo_min_snippet_chars,
            ),
        ]
    )


def _academic(research: ResearchSettings, reader: HttpReader) -> list[DocumentSearch]:
    reader = replace(reader, timeout=research.academic_timeout)
    results, max_chars = research.academic_results_per_query, research.academic_max_abstract_chars
    openalex = OpenAlexSearchEngine(
        reader, USER_AGENT, results, max_chars, api_key=research.openalex_api_key
    )
    arxiv = ArxivSearchEngine(reader, USER_AGENT, results, max_chars)
    return [
        DomainFilterDecorator(EngineSearch(openalex, skips_failures=True)),
        DomainFilterDecorator(
            EngineSearch(arxiv, pause=research.arxiv_query_delay, skips_failures=True)
        ),
    ]
