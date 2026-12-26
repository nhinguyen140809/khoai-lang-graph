"""What the corpus builder reads about one search."""

from __future__ import annotations

import pytest

from khoailanggraph.modules.workflow.requirements_graph.research.page_grading import Voice
from khoailanggraph.modules.workflow.requirements_graph.research.search_report import (
    report_of,
)
from khoailanggraph.shared.search.contract import SearchHit, SearchResult
from support.run_context import AGENT_LIMITS

MAX_SHOWN = AGENT_LIMITS.corpus_search_max_shown_pages


def _pages(count: int) -> list[SearchHit]:
    return [
        {
            "title": f"Page {n}",
            "url": f"https://a.example/{n}",
            "publisher": "Forum",
            "year": "",
            "text": "Hi",
        }
        for n in range(1, count + 1)
    ]


@pytest.mark.parametrize(
    ("found", "fresh", "voices", "advice"),
    [
        (0, 0, [], "Try other words"),
        (2, 0, [], "You have seen all of them"),
        (1, 1, [Voice.NONE], "None of them lets the people speak"),
    ],
    ids=["nothing found", "nothing new", "nobody speaks"],
)
def test_a_search_that_brought_little_says_what_to_try_next(
    found: int, fresh: int, voices: list[Voice], advice: str
) -> None:
    report = report_of(SearchResult(hits=_pages(found)), _pages(fresh), AGENT_LIMITS, voices)

    assert report.splitlines()[1].startswith(advice)


def test_a_search_that_let_the_people_speak_lists_the_pages_and_gives_no_advice() -> None:
    report = report_of(SearchResult(hits=_pages(1)), _pages(1), AGENT_LIMITS, [Voice.FIRST_HAND])

    assert report == (
        "1 pages, 1 new.\n[1] Page 1 | Forum | https://a.example/1 | the people speak\n    Hi"
    )


def test_only_the_first_pages_are_shown_and_the_report_says_so() -> None:
    report = report_of(
        SearchResult(hits=_pages(MAX_SHOWN + 1)), _pages(MAX_SHOWN + 1), AGENT_LIMITS
    )

    assert f"The first {MAX_SHOWN} are shown; all of them are kept." in report
    assert f"[{MAX_SHOWN}]" in report
    assert f"[{MAX_SHOWN + 1}]" not in report


def test_a_source_that_did_not_respond_is_named() -> None:
    report = report_of(SearchResult(hits=_pages(1), failed=("Tavily",)), _pages(1), AGENT_LIMITS)

    assert "These sources did not answer: Tavily." in report
