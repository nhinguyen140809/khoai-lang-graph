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
        timeout=research.keyless_timeout,
        max_attempts=research.research_max_attempts,
        retry_delay=research.research_retry_delay,
        max_retry_delay=research.research_retry_max_delay,
        max_retry_after=research.research_max_retry_after,
    )
    return Readers(
        tavily=replace(base, timeout=research.tavily_timeout),
        web=base,
        academic=replace(base, timeout=research.academic_timeout),
    )
