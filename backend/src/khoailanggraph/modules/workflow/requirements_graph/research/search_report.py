"""What the corpus builder reads about one search: how much is new, which sources did not answer,
what to try next, and the new pages.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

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

_VOICE_WORDS = {
    Voice.FIRST_HAND: "the people speak",
    Voice.REPORTED: "reports what they say or do",
    Voice.UNKNOWN: "not clear who speaks",
    Voice.NONE: "nobody concerned speaks",
    Voice.OFF_TOPIC: "off topic",
}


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
    count = f"{found} pages, {fresh} new."
    if fresh <= max_shown:
        return count
    return f"{count} The first {max_shown} are shown; all of them are kept."


def _silent_sources(names: Sequence[str]) -> str:
    """Says which sources did not answer, so that their silence is not read as "nothing found"."""
    if not names:
        return ""
    return (
        f"These sources did not answer: {', '.join(names)}. That does not mean that they have "
        "nothing on the topic."
    )


def _next_step(found: int, fresh: int, voices: Sequence[Voice]) -> str:
    """What to try next when the search brought nothing, nothing new or nobody who speaks."""
    if not found:
        return "Try other words, or another kind of document."
    if not fresh:
        return "You have seen all of them. Try another angle or another kind of document."
    if voices and not HEARD.intersection(voices):
        return (
            "None of them lets the people speak. Try the words that they would use, another kind "
            "of document, or a neighboring group or field."
        )
    return ""


def _shown_pages(
    pages: Sequence[Mapping[str, object]], voices: Sequence[Voice], limits: AgentSettings
) -> list[str]:
    marks = [f" | {_VOICE_WORDS[voice]}" for voice in voices] or [""] * len(pages)
    marked = list(zip(pages, marks, strict=True))[: limits.corpus_search_max_shown_pages]
    return [
        _page_line(index, page, mark, limits.corpus_search_max_snippet_chars)
        for index, (page, mark) in enumerate(marked, start=1)
    ]


def _page_line(index: int, page: Mapping[str, object], mark: str, max_chars: int) -> str:
    text = collapse_whitespace(str(page["text"]))[:max_chars]
    return f"[{index}] {page['title']} | {page['publisher']} | {page['url']}{mark}\n    {text}"
