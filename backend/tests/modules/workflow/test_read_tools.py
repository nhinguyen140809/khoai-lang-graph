"""The tools with which an agent reads the entries and the interviews of the project."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.modules.workflow.application.ports import (
    ArtifactRecord,
    ArtifactRef,
    EntryReader,
    ItemRecord,
)
from khoailanggraph.modules.workflow.domain.role_execution import RoleTool
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.tools.read_scope import ReadScope
from khoailanggraph.modules.workflow.requirements_graph.tools.read_tools import (
    ENTRIES_OVERVIEW,
    ENTRIES_READ,
    entries_overview,
    entries_read,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.tool_registry import (
    StepTools,
    UnknownToolError,
    tools_of,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.transcript_tools import (
    TRANSCRIPT_READ,
    TRANSCRIPT_SEARCH,
    transcript_read,
    transcript_search,
)
from khoailanggraph.shared.agents.tools import AgentTool, ToolError, ToolErrorCode

if TYPE_CHECKING:
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind

READABLE = (kinds.PERSONA_CATALOG, kinds.INTERVIEW_TRANSCRIPT)
ANSWERS = ("I wait for a room every morning.", "Booking takes too long.", "The rooms are fine.")
CATALOG_ID, TRANSCRIPT_ID = "catalog-1", "transcript-1"


def _item(kind: ItemKind, key: str, content: dict[str, object]) -> ItemRecord:
    return {
        "item_id": f"id-{key}",
        "kind": kind,
        "key": key,
        "version": 1,
        "review_status": ReviewStatus.DRAFT,
        "content": content,
        "links": [],
    }


def _artifact(artifact_id: str, kind: ArtifactKind, items: list[ItemRecord]) -> ArtifactRecord:
    return {
        "artifact_id": artifact_id,
        "kind": kind,
        "title": kind.replace("_", " ").capitalize(),
        "version": 1,
        "review_status": ReviewStatus.DRAFT,
        "content": {},
        "items": items,
    }


class FakeInterviewedProject(EntryReader):
    """One persona, PER-001, and its interview of three answers."""

    def __init__(self) -> None:
        persona = _item(kinds.PERSONA, "PER-001", {"name": "Lan"})
        messages = [
            _item(
                kinds.INTERVIEW_MESSAGE,
                f"PER-001#{position}",
                {"speaker": "PER-001", "content": words},
            )
            for position, words in enumerate(ANSWERS, start=1)
        ]
        self._artifacts = {
            kinds.PERSONA_CATALOG: _artifact(CATALOG_ID, kinds.PERSONA_CATALOG, [persona]),
            kinds.INTERVIEW_TRANSCRIPT: _artifact(
                TRANSCRIPT_ID, kinds.INTERVIEW_TRANSCRIPT, messages
            ),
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
        ref: ArtifactRef = {
            "artifact_id": found["artifact_id"],
            "kind": found["kind"],
            "title": found["title"],
            "version": found["version"],
        }
        return [ref]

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
    return ReadScope(FakeInterviewedProject(), "project-1", READABLE)


def test_the_overview_counts_the_items_of_each_artifact() -> None:
    tool = entries_overview(_scope(), "List.")

    text = tool.invoke({})

    assert "persona_catalog 'Persona catalog' v1 (persona: 1)" in text
    assert "(interview_message: 3)" in text


def test_a_read_by_key_names_the_keys_that_name_no_item() -> None:
    tool = entries_read(_scope(), "Read.", max_keys=2, max_chars=MAX_CHARS)

    text = tool.invoke({"keys": ["PER-001", "RR-404"]})

    assert '"key": "PER-001"' in text
    assert text.endswith(
        "No item has the key RR-404. Take the keys from the overview of the "
        "entries or from the lines of an interview."
    )


def test_a_read_keeps_whole_items_within_its_size_and_names_the_keys_left_out() -> None:
    tool = entries_read(_scope(), "Read.", max_keys=2, max_chars=1)

    text = tool.invoke({"keys": ["PER-001", "PER-001#1"]})

    assert json.loads(text.splitlines()[0])["key"] == "PER-001"
    assert text.splitlines()[1:] == [
        (
            "The items PER-001#1 are not shown, to keep this result within its size. Call "
            "`entries_read` again with these keys to read them."
        )
    ]


def test_a_read_of_keys_that_name_no_item_fails_as_not_found() -> None:
    tool = entries_read(_scope(), "Read.", max_keys=2, max_chars=MAX_CHARS)

    with pytest.raises(ToolError) as raised:
        tool.invoke({"keys": ["RR-404"]})

    assert raised.value.code is ToolErrorCode.NOT_FOUND


def test_a_read_of_more_keys_than_the_limit_is_refused_by_the_schema() -> None:
    tool = entries_read(_scope(), "Read.", max_keys=1, max_chars=MAX_CHARS)

    with pytest.raises(ValueError, match="at most 1 item"):
        tool.invoke({"keys": ["PER-001", "PER-002"]})


def test_an_interview_is_read_whole_or_between_two_positions() -> None:
    tool = transcript_read(_scope(), "Read.")

    whole = tool.invoke({"persona": "PER-001"}).splitlines()
    middle = tool.invoke({"persona": "PER-001", "first_position": 2, "last_position": 2})

    assert [line.split(" ", 1)[0] for line in whole] == ["PER-001#1", "PER-001#2", "PER-001#3"]
    assert middle == f"PER-001#2 persona: {ANSWERS[1]}"


def test_the_interview_of_an_unknown_persona_names_the_personas_there_are() -> None:
    tool = transcript_read(_scope(), "Read.")

    with pytest.raises(ToolError, match="The personas are PER-001") as raised:
        tool.invoke({"persona": "PER-009"})

    assert raised.value.code is ToolErrorCode.NOT_FOUND


def test_a_search_finds_a_phrase_in_any_case_and_says_how_many_more_there_are() -> None:
    tool = transcript_search(_scope(), "Find.", max_matches=1)

    text = tool.invoke({"query": "ROOM"}).splitlines()

    assert text[0] == f"PER-001#1 persona: {ANSWERS[0]}"
    assert text[1].startswith("1 more messages hold it.")


def test_a_search_that_finds_nothing_says_so() -> None:
    tool = transcript_search(_scope(), "Find.", max_matches=5)

    assert tool.invoke({"query": "parking"}).startswith("No message holds `parking`.")


def test_the_tools_that_a_role_names_come_in_its_order_with_their_descriptions() -> None:
    settings = get_settings().agents
    readers = (ENTRIES_OVERVIEW, ENTRIES_READ, TRANSCRIPT_READ, TRANSCRIPT_SEARCH)
    named = [RoleTool(name) for name in reversed(readers)]

    tools = tools_of(named, StepTools(_scope(), settings))

    assert [tool.name for tool in tools] == [tool.name for tool in named]
    read = next(tool for tool in tools if tool.name == ENTRIES_READ)
    assert isinstance(read, AgentTool)
    assert f"at most {settings.read_tools_max_keys} keys" in read.description


def test_a_tool_that_the_workflow_does_not_have_is_refused() -> None:
    with pytest.raises(UnknownToolError):
        tools_of([RoleTool("entries_delete")], StepTools(_scope(), get_settings().agents))
