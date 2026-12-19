"""How each kind of research source is read: the time limit of its requests, and their retry."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from khoailanggraph.tools.http import HttpReader

if TYPE_CHECKING:
    from khoailanggraph.settings.research import ResearchSettings


@dataclass(frozen=True)
class Readers:
    """The reader of each kind of source."""

    tavily: HttpReader
    web: HttpReader
    academic: HttpReader


def readers_of(research: ResearchSettings) -> Readers:
    """The readers with the limits of the settings."""
    base = HttpReader(
        timeout_seconds=research.web_request_seconds,
        attempts=research.research_request_attempts,
        backoff_seconds=research.research_retry_backoff_seconds,
        backoff_cap_seconds=research.research_retry_backoff_cap_seconds,
        retry_after_cap_seconds=research.research_retry_after_cap_seconds,
    )
    return Readers(
        tavily=replace(base, timeout_seconds=research.tavily_request_seconds),
        web=base,
        academic=replace(base, timeout_seconds=research.academic_request_seconds),
    )
