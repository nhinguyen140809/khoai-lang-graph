"""How each kind of research source is searched, and how the time of one search is shared."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.shared.search.http_reader import HttpReader

if TYPE_CHECKING:
    from khoailanggraph.settings.research import ResearchSettings


@dataclass(frozen=True, kw_only=True)
class Source:
    """How one source is searched."""

    reader: HttpReader
    # The pause between two queries.
    query_delay: timedelta = timedelta(0)
    # The text of a hit is cut at this length; None keeps all of it.
    max_text_chars: int | None = None


@dataclass(frozen=True, kw_only=True)
class ApiSource(Source):
    """A source that is told how many results to answer with."""

    results_per_query: int


@dataclass(frozen=True, kw_only=True)
class WikipediaSource(ApiSource):
    """Wikipedia, where the pages of the first results are read."""

    max_pages: int


@dataclass(frozen=True, kw_only=True)
class DuckDuckGoSource(Source):
    """DuckDuckGo, where the page of a result is read when its snippet is short."""

    max_pages: int
    max_page_size: int
    min_snippet_chars: int


@dataclass(frozen=True)
class KeylessSources:
    """The web sources that need no key."""

    wikipedia: WikipediaSource
    duckduckgo: DuckDuckGoSource


@dataclass(frozen=True)
class AcademicSources:
    """The sources of paper abstracts."""

    openalex: ApiSource
    arxiv: ApiSource


@dataclass(frozen=True)
class Sources:
    """Every source, grouped by the part of the search that uses it."""

    tavily: ApiSource
    keyless: KeylessSources
    academic: AcademicSources


@dataclass(frozen=True)
class SearchTime:
    """How long each part of one search may take, counted from its start."""

    web: timedelta
    # After this, the academic part starts no new request.
    academic: timedelta
    # After this, the search goes on without the academic part.
    academic_end: timedelta


def sources_of(research: ResearchSettings) -> Sources:
    """The sources with the limits of the settings."""
    keyless_reader = HttpReader(
        timeout=research.keyless_timeout,
        max_attempts=research.research_max_attempts,
        retry_delay=research.research_retry_delay,
        max_retry_delay=research.research_retry_max_delay,
        max_retry_after=research.research_max_retry_after,
        min_timeout=research.research_min_request_time,
    )
    openalex = ApiSource(
        reader=replace(keyless_reader, timeout=research.academic_timeout),
        results_per_query=research.academic_results_per_query,
        max_text_chars=research.academic_max_abstract_chars,
    )
    return Sources(
        tavily=ApiSource(
            reader=replace(keyless_reader, timeout=research.tavily_timeout),
            results_per_query=research.tavily_results_per_query,
        ),
        keyless=KeylessSources(
            wikipedia=WikipediaSource(
                reader=keyless_reader,
                query_delay=research.wikipedia_query_delay,
                results_per_query=research.wikipedia_results_per_query,
                max_pages=research.wikipedia_max_pages,
                max_text_chars=research.keyless_max_page_chars,
            ),
            duckduckgo=DuckDuckGoSource(
                reader=keyless_reader,
                query_delay=research.duckduckgo_query_delay,
                max_pages=research.duckduckgo_max_pages,
                max_page_size=research.duckduckgo_max_page_size,
                min_snippet_chars=research.duckduckgo_min_snippet_chars,
                max_text_chars=research.keyless_max_page_chars,
            ),
        ),
        academic=AcademicSources(
            openalex=openalex, arxiv=replace(openalex, query_delay=research.arxiv_query_delay)
        ),
    )


def search_time(call_limit: timedelta, research: ResearchSettings) -> SearchTime:
    """Share the time that the run gives one call of the search between its parts."""
    academic = max(
        call_limit * research.research_academic_ratio, research.research_min_academic_time
    )
    return SearchTime(
        web=max(call_limit - research.research_join_margin, research.research_min_web_time),
        academic=academic,
        academic_end=academic + research.academic_timeout + research.research_last_request_margin,
    )
