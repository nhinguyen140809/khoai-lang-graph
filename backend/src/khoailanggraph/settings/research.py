"""The search providers of the corpus builder."""

from __future__ import annotations

from typing import Annotated

from pydantic import PositiveInt  # noqa: TC002 - pydantic reads the annotation at run time

from khoailanggraph.settings.config_file import InFile
from khoailanggraph.settings.env import EnvSettings
from khoailanggraph.shared.types.duration import Duration  # noqa: TC001 - pydantic reads the annotation at run time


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
    tavily_timeout: Annotated[Duration, InFile("research.web_search.tavily_timeout")]
    keyless_timeout: Annotated[Duration, InFile("research.web_search.keyless_timeout")]
    academic_timeout: Annotated[Duration, InFile("research.academic_search.timeout")]
    # How many times a request is sent when it fails in a way that may pass (a timeout, a lost
    # connection, 429 or 5xx), and the first wait before it is sent again.
    research_max_attempts: Annotated[PositiveInt, InFile("research.retry.max_attempts")]
    research_retry_delay: Annotated[Duration, InFile("research.retry.delay")]
    # The longest wait between two attempts, and the longest wait that a `Retry-After` answer may
    # ask for before the request is given up.
    research_retry_max_delay: Annotated[Duration, InFile("research.retry.max_delay")]
    research_max_retry_after: Annotated[Duration, InFile("research.retry.max_retry_after")]
