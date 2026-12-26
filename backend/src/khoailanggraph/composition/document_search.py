"""Builds the document search of a run from the settings: the sources of each group, with their
limits, and one search for each kind of document.

A new source is an engine in `shared/search/engines`, added here to the group it belongs to.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import timedelta
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.research.document_kinds import (
    ANY_KIND,
    KINDS,
    SourceGroup,
    WebHints,
)
from khoailanggraph.shared.search.combinations import (
    FallbackSearch,
    MergedSearch,
    RoutedSearch,
    TimedSearch,
)
from khoailanggraph.shared.search.engine_decorators import (
    ShorterQueryDecorator,
    TitleMatchDecorator,
)
from khoailanggraph.shared.search.engine_search import EngineSearch
from khoailanggraph.shared.search.engines.arxiv import ArxivSearchEngine
from khoailanggraph.shared.search.engines.duckduckgo import DuckDuckGoSearchEngine, WebPageReader
from khoailanggraph.shared.search.engines.hacker_news import HackerNewsSearchEngine
from khoailanggraph.shared.search.engines.openalex import OpenAlexSearchEngine
from khoailanggraph.shared.search.engines.stack_exchange import StackExchangeSearchEngine
from khoailanggraph.shared.search.engines.tavily import TavilySearchEngine
from khoailanggraph.shared.search.engines.wikipedia import (
    WikipediaPageReader,
    WikipediaSearchEngine,
)
from khoailanggraph.shared.search.http_reader import HttpReader
from khoailanggraph.shared.search.query_language import language_of
from khoailanggraph.shared.search.search_decorators import (
    DomainFilterDecorator,
    FixedOptionsDecorator,
    PageTextDecorator,
    QueryWordsDecorator,
    SitesDecorator,
)

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from khoailanggraph.modules.workflow.requirements_graph.research.document_kinds import (
        DocumentKind,
    )
    from khoailanggraph.shared.search.contract import DocumentSearch, SearchEngine
    from khoailanggraph.shared.settings.research import ResearchSettings

# How the application names itself to the sources that ask for it.
USER_AGENT = "khoailanggraph-research/0.1 (capstone student project)"
# What is kept of a query that is too long for a source that wants every word in a document.
SHORTER_QUERIES = (3, 2)
# How many words of a query the title of a post or a preprint must have.
WORDS_IN_TITLE = 2


@dataclass(frozen=True)
class SearchTime:
    """How long the groups of one search may take, counted from its start."""

    # After this, the web search starts no new request.
    web: timedelta
    # After this, the papers and the communities start no new request.
    specialist: timedelta
    # The search goes on without a group that has not answered by then.
    end: timedelta


def new_document_search(
    research: ResearchSettings, call_limit: timedelta
) -> Callable[[], DocumentSearch]:
    """What builds the search of one run. It looks `run_search_builder` up when called, so that a
    test or a script can replace how the search of a run is built."""
    return lambda: run_search_builder(research, call_limit)


def make_document_search(research: ResearchSettings, call_limit: timedelta) -> DocumentSearch:
    """One search that picks its sources by the kind of document. A source that fails is named in
    the result, and the others still answer."""
    # A run refuses a call that outlasts its limit, so the groups work side by side within it.
    time = search_time(call_limit, research)
    reader = _reader_of(research)
    groups = {
        SourceGroup.WEB: [TimedSearch("web", _web(research, reader), time.web, time.end)],
        SourceGroup.SITES: [TimedSearch("sites", _sites(research, reader), time.web, time.end)],
        SourceGroup.PAPERS: _side_by_side("papers", _papers(research, reader), time, research),
        SourceGroup.COMMUNITIES: _side_by_side(
            "communities", _communities(research, reader), time, research
        ),
    }
    return RoutedSearch(
        routes={key: _search_of(kind, groups) for key, kind in KINDS.items()},
        default=_search_of(ANY_KIND, groups),
    )


# How the search of a run is built; a test or a script replaces it to search offline.
run_search_builder: Callable[[ResearchSettings, timedelta], DocumentSearch] = make_document_search


def search_time(call_limit: timedelta, research: ResearchSettings) -> SearchTime:
    """Divide the time that a run gives one call of the search between its groups."""
    end = max(call_limit - research.research_join_margin, research.research_min_web_time)
    return SearchTime(
        web=max(end - research.research_last_request_margin, research.research_min_web_time),
        specialist=max(
            call_limit * research.research_specialist_ratio, research.research_min_specialist_time
        ),
        end=end,
    )


def _search_of(
    kind: DocumentKind, groups: Mapping[SourceGroup, list[TimedSearch]]
) -> DocumentSearch:
    """The search of one kind, with the hints of the language that the query is written in."""
    return RoutedSearch(
        routes={
            language: _with_hints(kind, hints, groups) for language, hints in kind.hints.items()
        },
        default=_with_hints(kind, WebHints(), groups),
        route_of=lambda queries, _options: language_of(" ".join(queries)),
    )


def _with_hints(
    kind: DocumentKind, hints: WebHints, groups: Mapping[SourceGroup, list[TimedSearch]]
) -> DocumentSearch:
    aimed = {
        **groups,
        SourceGroup.WEB: [
            replace(timed, search=_aimed(timed.search, kind, hints))
            for timed in groups[SourceGroup.WEB]
        ],
        SourceGroup.SITES: [
            replace(timed, search=SitesDecorator(timed.search, hints.sites))
            for timed in groups[SourceGroup.SITES]
        ],
    }
    return MergedSearch([timed for group in kind.groups for timed in aimed[group]])


def _aimed(web: DocumentSearch, kind: DocumentKind, hints: WebHints) -> DocumentSearch:
    """The web search with the words of a kind of document, and for news only when it is news."""
    aimed = FixedOptionsDecorator(web, {"news": True}) if kind.news else web
    return QueryWordsDecorator(aimed, hints.words) if hints.words else aimed


def _side_by_side(
    name: str, searches: list[EngineSearch], time: SearchTime, research: ResearchSettings
) -> list[TimedSearch]:
    """The sources of a group as one timed search, so that a group with many sources does not
    outweigh the others; none when the group is switched off."""
    if not searches:
        return []
    wait = min(time.specialist + research.research_last_request_margin, time.end)
    inside = MergedSearch(
        [TimedSearch(search.name, search, time.specialist, wait) for search in searches]
    )
    return [TimedSearch(name, DomainFilterDecorator(inside), time.specialist, time.end)]


def _reader_of(research: ResearchSettings) -> HttpReader:
    return HttpReader(
        timeout=research.keyless_timeout,
        max_attempts=research.research_max_attempts,
        retry_delay=research.research_retry_delay,
        max_retry_delay=research.research_retry_max_delay,
        max_retry_after=research.research_max_retry_after,
        min_timeout=research.research_min_request_time,
    )


def _web(research: ResearchSettings, reader: HttpReader) -> DocumentSearch:
    """Wikipedia comes last: it describes a topic, while the voices of people are on the pages that
    the others find."""
    searches = [*_web_searches(research, reader), _wikipedia(research, reader)]
    return FallbackSearch(searches)


def _sites(research: ResearchSettings, reader: HttpReader) -> DocumentSearch:
    return FallbackSearch(_web_searches(research, reader))


def _web_searches(research: ResearchSettings, reader: HttpReader) -> list[DocumentSearch]:
    """Tavily when it has a key, then DuckDuckGo, which needs none."""
    searches = [_duckduckgo(research, reader)]
    if research.tavily_api_key:
        searches.insert(0, _tavily(research, reader, research.tavily_api_key))
    return searches


def _tavily(research: ResearchSettings, reader: HttpReader, api_key: str) -> DocumentSearch:
    engine = TavilySearchEngine(
        reader=replace(reader, timeout=research.tavily_timeout),
        api_key=api_key,
        results_per_query=research.tavily_results_per_query,
    )
    return DomainFilterDecorator(EngineSearch("Tavily", engine))


def _duckduckgo(research: ResearchSettings, reader: HttpReader) -> DocumentSearch:
    engine = DuckDuckGoSearchEngine(reader)
    return PageTextDecorator(
        DomainFilterDecorator(
            EngineSearch("DuckDuckGo", engine, pause=research.duckduckgo_query_delay)
        ),
        pages=WebPageReader(
            reader, research.duckduckgo_max_page_size, research.keyless_max_page_chars
        ),
        max_pages=research.duckduckgo_max_pages,
        enough_chars=research.duckduckgo_min_snippet_chars,
    )


def _wikipedia(research: ResearchSettings, reader: HttpReader) -> DocumentSearch:
    engine = WikipediaSearchEngine(reader, USER_AGENT, research.wikipedia_results_per_query)
    return PageTextDecorator(
        DomainFilterDecorator(
            EngineSearch("Wikipedia", engine, pause=research.wikipedia_query_delay)
        ),
        pages=WikipediaPageReader(reader, USER_AGENT, research.keyless_max_page_chars),
        max_pages=research.wikipedia_max_pages,
    )


def _strict(engine: SearchEngine, pause: timedelta = timedelta(0)) -> SearchEngine:
    """A source that wants every word of the query: it is asked again with fewer words, and then
    only the titles that are still about the whole query count."""
    return TitleMatchDecorator(
        ShorterQueryDecorator(engine, SHORTER_QUERIES, pause), WORDS_IN_TITLE
    )


def _papers(research: ResearchSettings, reader: HttpReader) -> list[EngineSearch]:
    if not research.academic_search_enabled:
        return []
    reader = replace(reader, timeout=research.academic_timeout)
    results, max_chars = research.academic_results_per_query, research.academic_max_abstract_chars
    openalex = OpenAlexSearchEngine(
        reader, USER_AGENT, results, max_chars, api_key=research.openalex_api_key
    )
    pause = research.arxiv_query_delay
    arxiv = ArxivSearchEngine(reader, USER_AGENT, results, max_chars, research.arxiv_categories)
    return [
        EngineSearch("OpenAlex", openalex),
        EngineSearch("arXiv", _strict(arxiv, pause), pause=pause),
    ]


def _communities(research: ResearchSettings, reader: HttpReader) -> list[EngineSearch]:
    if not research.community_search_enabled:
        return []
    reader = replace(reader, timeout=research.community_timeout)
    results, max_chars = research.community_results_per_query, research.community_max_post_chars
    sites = {
        f"Stack Exchange {site}": StackExchangeSearchEngine(
            reader, USER_AGENT, site, results, max_chars, api_key=research.stack_exchange_api_key
        )
        for site in research.stack_exchange_sites
    }
    engines: dict[str, SearchEngine] = {
        **sites,
        "Hacker News": HackerNewsSearchEngine(reader, USER_AGENT, results, max_chars),
    }
    return [EngineSearch(name, _strict(engine)) for name, engine in engines.items()]
