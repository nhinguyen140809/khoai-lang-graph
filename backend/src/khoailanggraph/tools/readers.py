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
        timeout_seconds=research.keyless_timeout.total_seconds(),
        attempts=research.research_max_attempts,
        backoff_seconds=research.research_retry_delay.total_seconds(),
        backoff_cap_seconds=research.research_retry_max_delay.total_seconds(),
        retry_after_cap_seconds=research.research_max_retry_after.total_seconds(),
    )
    return Readers(
        tavily=replace(base, timeout_seconds=research.tavily_timeout.total_seconds()),
        web=base,
        academic=replace(base, timeout_seconds=research.academic_timeout.total_seconds()),
    )
