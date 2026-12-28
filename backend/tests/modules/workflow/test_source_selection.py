"""The corpus builder keeps a page by the id that its search gave it: the step copies the page, so
the corpus holds only what was found, and each page once."""

from __future__ import annotations

import pytest

from khoailanggraph.modules.workflow.requirements_graph.nodes.source_selection import (
    SOURCES_SELECT,
    source_selection_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.corpus_outputs import (
    SourceSelection,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import FoundPages
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode
from khoailanggraph.shared.search.contract import SearchHit

PAGE = SearchHit(
    title="Students on finding mentors",
    url="https://forum.example/mentors",
    publisher="Student forum",
    year="2025",
    text="I never know whom to ask for help with my thesis.",
)
UPLOAD = SearchHit(
    title="",
    url="upload://interviews.md",
    publisher="upload",
    year="",
    text="The mentors said they decline most requests.",
)


def _selection(hit_id: str) -> SourceSelection:
    return SourceSelection.model_validate(
        {
            "ref": "s1",
            "hit_id": hit_id,
            "source_type": "forum_thread",
            "relevance_reason": "Students say where they look for mentors.",
        }
    )


def _found(*pages: SearchHit) -> FoundPages:
    found = FoundPages()
    for page in pages:
        found.add(page)
    return found


def test_a_kept_page_is_copied_from_what_the_search_found() -> None:
    kind = source_selection_kind(_found(PAGE), set())

    content = kind.content_of(kind.prepared(_selection("H1")))

    assert kind.tool_name == SOURCES_SELECT
    assert content == {
        "title": PAGE["title"],
        "url": PAGE["url"],
        "publisher": PAGE["publisher"],
        "year": PAGE["year"],
        "excerpt": PAGE["text"],
        "text": PAGE["text"],
        "origin": "web",
        "source_type": "forum_thread",
        "relevance_reason": "Students say where they look for mentors.",
    }


def test_an_upload_without_a_title_is_kept_under_its_address() -> None:
    kind = source_selection_kind(_found(UPLOAD), set())

    content = kind.content_of(kind.prepared(_selection("H1")))

    assert (content["title"], content["origin"]) == (UPLOAD["url"], "upload")


def test_an_id_that_no_page_has_is_refused_with_the_id() -> None:
    kind = source_selection_kind(_found(PAGE), set())

    with pytest.raises(ToolError) as refused:
        kind.prepared(_selection("H7"))

    assert refused.value.code is ToolErrorCode.NOT_FOUND
    assert "`H7`" in str(refused.value)


@pytest.mark.parametrize("held", [{PAGE["url"]}, set()])
def test_a_page_that_the_corpus_holds_is_not_kept_again(held: set[str]) -> None:
    kind = source_selection_kind(_found(PAGE), held)
    if not held:
        kind.content_of(kind.prepared(_selection("H1")))

    with pytest.raises(ToolError) as refused:
        kind.prepared(_selection("H1"))

    assert refused.value.code is ToolErrorCode.RULE_VIOLATION
