"""What the corpus builder reads about one search: how much is new, which sources did not answer,
what to try next, and the new pages.
"""

from __future__ import annotations

from importlib import resources
from typing import TYPE_CHECKING

from pydantic import BaseModel
from yaml import safe_load

from khoailanggraph.modules.workflow.requirements_graph.research.page_grading import (
    HEARD,
    Voice,
)
from khoailanggraph.shared.texts.plain_text import collapse_whitespace

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
        AgentSettings,
    )
    from khoailanggraph.shared.search.contract import SearchResult


class _ReportWords(BaseModel):
    """The words of the report, as `search_report.yaml` holds them."""

    count: str
    count_capped: str
    silent_sources: str
    found_nothing: str
    nothing_new: str
    nobody_speaks: str
    voices: dict[Voice, str]


# The words of the report live beside its code, as the words of a prompt do.
_WORDS = _ReportWords.model_validate(
    safe_load((resources.files(__package__) / "search_report.yaml").read_text(encoding="utf-8"))
)


def report_of(
    result: SearchResult,
    fresh: Sequence[Mapping[str, object]],
    limits: AgentSettings,
    voices: Sequence[Voice] = (),
) -> str:
    """The report of a search that found the pages `fresh` for the first time, with who speaks in
    each of them when that was graded."""
    parts = [
        _count_of(len(result.hits), len(fresh), limits.corpus_search_max_shown_pages),
        _silent_sources(result.failed),
        _next_step(len(result.hits), len(fresh), voices),
        *_shown_pages(fresh, voices, limits),
    ]
    return "\n".join(part for part in parts if part)


def _count_of(found: int, fresh: int, max_shown: int) -> str:
    count = _WORDS.count.format(found=found, fresh=fresh)
    if fresh <= max_shown:
        return count
    return f"{count} {_WORDS.count_capped.format(max_shown=max_shown)}"


def _silent_sources(names: Sequence[str]) -> str:
    """Says which sources did not answer, so that their silence is not read as "nothing found"."""
    if not names:
        return ""
    return _WORDS.silent_sources.format(names=", ".join(names))


def _next_step(found: int, fresh: int, voices: Sequence[Voice]) -> str:
    """What to try next when the search brought nothing, nothing new or nobody who speaks."""
    if not found:
        return _WORDS.found_nothing
    if not fresh:
        return _WORDS.nothing_new
    if voices and not HEARD.intersection(voices):
        return _WORDS.nobody_speaks
    return ""


def _shown_pages(
    pages: Sequence[Mapping[str, object]], voices: Sequence[Voice], limits: AgentSettings
) -> list[str]:
    marks = [f" | {_WORDS.voices[voice]}" for voice in voices] or [""] * len(pages)
    marked = list(zip(pages, marks, strict=True))[: limits.corpus_search_max_shown_pages]
    return [
        _page_line(str(page.get("hit_id") or index), page, mark, limits)
        for index, (page, mark) in enumerate(marked, start=1)
    ]


def _page_line(label: str, page: Mapping[str, object], mark: str, limits: AgentSettings) -> str:
    """One page as the agent reads it, under its id, else its place in the list."""
    text = collapse_whitespace(str(page["text"]))[: limits.corpus_search_max_snippet_chars]
    return f"[{label}] {page['title']} | {page['publisher']} | {page['url']}{mark}\n    {text}"
