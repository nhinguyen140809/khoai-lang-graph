"""The search providers of the corpus builder."""

from __future__ import annotations

from khoailanggraph.settings.env import EnvSettings


class ResearchSettings(EnvSettings):
    """The keys and parts of the research search."""

    # The key of the web search provider (Tavily). Without it, a keyless chain of DuckDuckGo
    # then Wikipedia serves the search.
    tavily_api_key: str | None = None
    # The academic part of the search: paper abstracts from OpenAlex and arXiv, added to the
    # web hits. The OpenAlex key is optional (a free key gives its own daily budget);
    # `research_academic=false` turns the whole part off.
    research_academic: bool = True
    openalex_api_key: str | None = None
