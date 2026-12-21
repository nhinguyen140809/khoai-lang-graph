"""The search providers of the corpus builder."""

from __future__ import annotations

from typing import Annotated

from pydantic import Field, PositiveInt

from khoailanggraph.settings.config_file import InFile
from khoailanggraph.settings.env import EnvSettings
from khoailanggraph.shared.types.duration import Duration  # noqa: TC001 - pydantic reads the annotation at run time
from khoailanggraph.shared.types.size import Size  # noqa: TC001 - pydantic reads the annotation at run time


class ResearchSettings(EnvSettings):
    """The keys, parts and request limits of the research search."""

    # The key of the web search provider (Tavily). Without it, a keyless chain of DuckDuckGo
    # then Wikipedia serves the search.
    tavily_api_key: str | None = None
    # The academic part of the search: paper abstracts from OpenAlex and arXiv, added to the
    # web hits. The OpenAlex key is optional (a free key gives its own daily budget);
    # `academic_search_enabled=false` turns the whole part off.
    academic_search_enabled: Annotated[bool, InFile("research.academic_search.enabled")]
    openalex_api_key: str | None = None
    # How long one request may take: to Tavily, to the keyless web sources and the
    # pages they find, and to the academic sources.
    tavily_timeout: Annotated[Duration, InFile("research.web_search.tavily.timeout")]
    keyless_timeout: Annotated[Duration, InFile("research.web_search.keyless.timeout")]
    academic_timeout: Annotated[Duration, InFile("research.academic_search.timeout")]
    # How many times a request is sent when it fails in a way that may pass (a timeout, a lost
    # connection, 429 or 5xx), and the first wait before it is sent again.
    research_max_attempts: Annotated[PositiveInt, InFile("research.retry.max_attempts")]
    research_retry_delay: Annotated[Duration, InFile("research.retry.delay")]
    # The longest wait between two attempts, and the longest wait that a `Retry-After` answer may
    # ask for before the request is given up.
    research_retry_max_delay: Annotated[Duration, InFile("research.retry.max_delay")]
    research_max_retry_after: Annotated[Duration, InFile("research.retry.max_retry_after")]
    # How many results one query asks for. DuckDuckGo has no such number: it answers with a page.
    # The pause between two queries keeps a site answering.
    tavily_results_per_query: Annotated[
        PositiveInt, InFile("research.web_search.tavily.results_per_query")
    ]
    wikipedia_results_per_query: Annotated[
        PositiveInt, InFile("research.web_search.keyless.wikipedia.results_per_query")
    ]
    wikipedia_query_delay: Annotated[
        Duration, InFile("research.web_search.keyless.wikipedia.query_delay")
    ]
    duckduckgo_query_delay: Annotated[
        Duration, InFile("research.web_search.keyless.duckduckgo.query_delay")
    ]
    arxiv_query_delay: Annotated[Duration, InFile("research.academic_search.arxiv_query_delay")]
    academic_results_per_query: Annotated[
        PositiveInt, InFile("research.academic_search.results_per_query")
    ]
    # How many of the first results have their page read, the most that is downloaded of a page, and
    # the length from which a snippet is enough without it.
    wikipedia_max_pages: Annotated[
        PositiveInt, InFile("research.web_search.keyless.wikipedia.max_pages")
    ]
    duckduckgo_max_pages: Annotated[
        PositiveInt, InFile("research.web_search.keyless.duckduckgo.max_pages")
    ]
    duckduckgo_max_page_size: Annotated[
        Size, InFile("research.web_search.keyless.duckduckgo.max_page_size")
    ]
    duckduckgo_min_snippet_chars: Annotated[
        PositiveInt, InFile("research.web_search.keyless.duckduckgo.min_snippet_chars")
    ]
    # How many characters are kept of a page and of an abstract.
    keyless_max_page_chars: Annotated[
        PositiveInt, InFile("research.web_search.keyless.max_page_chars")
    ]
    academic_max_abstract_chars: Annotated[
        PositiveInt, InFile("research.academic_search.max_abstract_chars")
    ]
    # How the web and the academic part, which run side by side, share the time of one search.
    research_academic_ratio: Annotated[
        float, Field(gt=0, le=1), InFile("research.time_budget.academic_ratio")
    ]
    research_min_academic_time: Annotated[Duration, InFile("research.time_budget.min_academic")]
    research_min_web_time: Annotated[Duration, InFile("research.time_budget.min_web")]
    research_join_margin: Annotated[Duration, InFile("research.time_budget.join_margin")]
    research_last_request_margin: Annotated[
        Duration, InFile("research.time_budget.last_request_margin")
    ]
    research_min_request_time: Annotated[Duration, InFile("research.time_budget.min_request")]
