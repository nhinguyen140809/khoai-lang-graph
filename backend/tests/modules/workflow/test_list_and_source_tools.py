"""The tools with which an agent lists the items of one kind a page at a time, follows the links of
an item, and reads the research documents of the project."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.workflow.application.ports import (
    ArtifactRecord,
    ArtifactRef,
    EntryReader,
    ItemRecord,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.tools.read_scope import ReadScope
from khoailanggraph.modules.workflow.requirements_graph.tools.read_tools import (
    entries_list,
    entries_trace,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.source_tools import (
    sources_find_quote,
    sources_read,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode

if TYPE_CHECKING:
    from khoailanggraph.shared.agents.tools import AgentTool
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType

TEXT = "Commuters circle the lots every morning. They park off campus when nothing is free."
READABLE = (kinds.REQUIREMENT_SPECIFICATION, kinds.PRODUCT_BACKLOG, kinds.RESEARCH_CORPUS)


def _item(
    kind: ItemKind,
    key: str,
    content: dict[str, object],
    links: tuple[tuple[LinkType, str, str | None], ...] = (),
) -> ItemRecord:
    return {
        "item_id": f"id-{key}",
        "kind": kind,
        "key": key,
        "version": 1,
        "review_status": ReviewStatus.DRAFT,
        "content": content,
        "links": [
            {
                "link_type": link_type,
                "targets": [target],
                "quotes": {} if quote is None else {target: quote},
            }
            for link_type, target, quote in links
        ],
    }


def _artifact(kind: ArtifactKind, items: list[ItemRecord]) -> ArtifactRecord:
    return {
        "artifact_id": f"artifact-{kind}",
        "kind": kind,
        "title": kind,
        "version": 1,
        "review_status": ReviewStatus.DRAFT,
        "content": {},
        "items": items,
    }


class FakeSpecifiedProject(EntryReader):
    """Three requirements, one story that implements the first, and one research document."""

    def __init__(self) -> None:
        requirements = [
            _item(kinds.SPEC_REQUIREMENT, f"REQ-00{number}", {"title": title})
            for number, title in ((3, "Export"), (1, "Login"), (2, "Search"))
        ]
        story = _item(
            kinds.BACKLOG_ITEM,
            "US-001",
            {"title": "Log in with the campus account"},
            ((kinds.DERIVED_FROM, "REQ-001", "Login"),),
        )
        document = _item(
            kinds.SOURCE_DOCUMENT,
            "SRC-001",
            {
                "title": "Parking survey",
                "url": "https://example.org/survey",
                "publisher": "Campus",
                "year": "2026",
                "excerpt": TEXT[:20],
                "text": TEXT,
                "origin": "web",
                "relevance_reason": "Students speak about parking.",
            },
        )
        self._artifacts = {
            kinds.REQUIREMENT_SPECIFICATION: _artifact(
                kinds.REQUIREMENT_SPECIFICATION, requirements
            ),
            kinds.PRODUCT_BACKLOG: _artifact(kinds.PRODUCT_BACKLOG, [story]),
            kinds.RESEARCH_CORPUS: _artifact(kinds.RESEARCH_CORPUS, [document]),
        }

    def read_artifact(
        self, project_id: str, kind: ArtifactKind, *, subject_id: str | None = None
    ) -> ArtifactRecord | None:
        del project_id, subject_id
        return self._artifacts.get(kind)

    def read_artifact_refs(self, project_id: str, kind: ArtifactKind) -> list[ArtifactRef]:
        del project_id
        found = self._artifacts.get(kind)
        if found is None:
            return []
        return [
            {
                "artifact_id": found["artifact_id"],
                "kind": found["kind"],
                "title": found["title"],
                "version": found["version"],
            }
        ]

    def read_item(self, item_id: str) -> ItemRecord:
        raise NotImplementedError(item_id)

    def read_items(self, artifact_id: str) -> list[ItemRecord]:
        return next(
            record["items"]
            for record in self._artifacts.values()
            if record["artifact_id"] == artifact_id
        )


# The characters of one read: room for every item of the tests.
MAX_CHARS = 10_000


def _scope() -> ReadScope:
    return ReadScope(FakeSpecifiedProject(), "project-1", READABLE)


def test_a_list_goes_in_the_order_of_the_keys_and_says_where_the_next_page_starts() -> None:
    tool = entries_list(_scope(), "List.", page_size=2, max_chars=MAX_CHARS)

    first = tool.invoke({"kind": "spec_requirement"})
    second = tool.invoke({"kind": "spec_requirement", "after_key": "REQ-002"})

    assert first.splitlines()[:2] == [
        "REQ-001 spec_requirement: Login",
        "REQ-002 spec_requirement: Search",
    ]
    assert "1 more items follow" in first
    assert "`after_key` REQ-002" in first
    assert second == "REQ-003 spec_requirement: Export"


def test_a_detailed_list_holds_the_whole_of_each_item() -> None:
    tool = entries_list(_scope(), "List.", page_size=5, max_chars=MAX_CHARS)

    text = tool.invoke({"kind": "backlog_item", "response_format": "detailed"})

    assert json.loads(text) == {
        "key": "US-001",
        "title": "Log in with the campus account",
        "derived_from": ["REQ-001"],
    }


def test_a_detailed_page_ends_before_the_item_that_does_not_fit_in_its_size() -> None:
    tool = entries_list(_scope(), "List.", page_size=5, max_chars=1)

    text = tool.invoke({"kind": "spec_requirement", "response_format": "detailed"})

    assert json.loads(text.splitlines()[0])["key"] == "REQ-001"
    assert "2 more items follow" in text
    assert "`after_key` REQ-001" in text


def test_a_list_of_a_kind_without_items_or_past_its_last_key_fails_as_not_found() -> None:
    tool = entries_list(_scope(), "List.", page_size=5, max_chars=MAX_CHARS)

    with pytest.raises(ToolError) as empty:
        tool.invoke({"kind": "persona"})
    with pytest.raises(ToolError) as past:
        tool.invoke({"kind": "spec_requirement", "after_key": "REQ-003"})

    assert empty.value.code is past.value.code is ToolErrorCode.NOT_FOUND
    assert "REQ-003" in str(past.value)


def test_a_trace_follows_the_links_of_an_item_both_ways_with_their_quotes() -> None:
    tool = entries_trace(_scope(), "Trace.")

    backward = tool.invoke({"key": "US-001", "direction": "backward"})
    forward = tool.invoke({"key": "REQ-001", "direction": "forward"})

    assert backward == 'derived_from REQ-001 spec_requirement: Login (quotes "Login")'
    assert (
        forward
        == 'derived_from US-001 backlog_item: Log in with the campus account (quotes "Login")'
    )


def test_a_trace_of_an_item_without_links_says_so() -> None:
    tool = entries_trace(_scope(), "Trace.")

    text = tool.invoke({"key": "REQ-002", "direction": "forward"})

    assert text == "REQ-002 has no forward links."


def test_a_document_is_read_a_page_at_a_time_cut_after_a_whole_word() -> None:
    tool = sources_read(_scope(), "Read.", max_chars=50)

    first = json.loads(tool.invoke({"key": "SRC-001"}))
    second = json.loads(tool.invoke({"key": "SRC-001", "first_char": first["next_char"]}))

    assert first["content"] == "Commuters circle the lots every morning. They "
    assert first["length"] == len(TEXT)
    assert first["content"] + second["content"] == TEXT
    assert second["next_char"] is None


def test_a_read_past_the_end_or_of_an_unknown_document_is_refused() -> None:
    tool = sources_read(_scope(), "Read.", max_chars=50)

    with pytest.raises(ToolError) as ended:
        tool.invoke({"key": "SRC-001", "first_char": len(TEXT)})
    with pytest.raises(ToolError) as unknown:
        tool.invoke({"key": "SRC-404"})

    assert ended.value.code is ToolErrorCode.INVALID_ARGUMENT
    assert unknown.value.code is ToolErrorCode.NOT_FOUND
    assert "SRC-001" in str(unknown.value)


def test_a_quote_is_given_back_as_the_document_writes_it_or_with_the_nearest_sentence() -> None:
    tool = sources_find_quote(_scope(), "Find.")

    found = json.loads(tool.invoke({"key": "SRC-001", "quote": "commuters CIRCLE the lots"}))
    missed = json.loads(
        tool.invoke({"key": "SRC-001", "quote": "They park far away when nothing is free."})
    )

    assert found == {"source": "SRC-001", "verbatim": True, "quote": "Commuters circle the lots"}
    assert missed == {
        "source": "SRC-001",
        "verbatim": False,
        "nearest": "They park off campus when nothing is free.",
    }


@pytest.mark.parametrize(
    ("tool", "args", "subjects"),
    [
        (
            entries_list(_scope(), "List.", page_size=2, max_chars=MAX_CHARS),
            {"kind": "spec_requirement"},
            ["Requirement"],
        ),
        (entries_trace(_scope(), "Trace."), {"key": "REQ-001", "direction": "forward"}, ["Login"]),
        (entries_trace(_scope(), "Trace."), {"key": "REQ-404", "direction": "forward"}, []),
        (sources_read(_scope(), "Read.", 50), {"key": "SRC-001"}, ["Parking survey"]),
        (sources_find_quote(_scope(), "Find."), {"key": "SRC-001", "quote": "lots"}, ["lots"]),
    ],
)
def test_a_call_is_about_what_its_item_kind_or_document_is_called(
    tool: AgentTool, args: dict[str, object], subjects: list[str]
) -> None:
    assert list(tool.subjects(tool.arguments.model_validate(args))) == subjects
