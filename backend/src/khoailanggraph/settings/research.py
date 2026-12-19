"""The search providers of the corpus builder."""

from __future__ import annotations

from pydantic import PositiveFloat, PositiveInt  # noqa: TC002 - pydantic reads the annotation at run time

from khoailanggraph.settings.env import EnvSettings


class ResearchSettings(EnvSettings):
    """The keys, parts and request limits of the research search."""

    # The key of the web search provider (Tavily). Without it, a keyless chain of DuckDuckGo
    # then Wikipedia serves the search.
    tavily_api_key: str | None = None
    # The academic part of the search: paper abstracts from OpenAlex and arXiv, added to the
    # web hits. The OpenAlex key is optional (a free key gives its own daily budget);
    # `research_academic=false` turns the whole part off.
    research_academic: bool = True
    openalex_api_key: str | None = None
    # How long one request may take, in seconds: to Tavily, to the keyless web sources and the
    # pages they find, and to the academic sources.
    tavily_request_seconds: PositiveFloat = 30.0
    web_request_seconds: PositiveFloat = 15.0
    academic_request_seconds: PositiveFloat = 10.0
    # How many times a request is sent when it fails in a way that may pass (a timeout, a lost
    # connection, 429 or 5xx), and the first wait before it is sent again, in seconds.
    research_request_attempts: PositiveInt = 2
    research_retry_backoff_seconds: PositiveFloat = 0.5
    # The longest wait between two attempts, and the longest wait that a `Retry-After` answer may
    # ask for before the request is given up, in seconds.
    research_retry_backoff_cap_seconds: PositiveFloat = 4.0
    research_retry_after_cap_seconds: PositiveFloat = 30.0
