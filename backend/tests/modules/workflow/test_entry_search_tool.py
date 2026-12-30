"""The tool with which an agent finds the items of the project by their words."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.composition.settings import get_settings
from khoailanggraph.modules.workflow.domain.role_execution import RoleTool
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.tools.entry_search_tool import (
    ENTRIES_SEARCH,
    entries_search,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.read_scope import ReadScope
from khoailanggraph.modules.workflow.requirements_graph.tools.tool_registry import (
    StepTools,
    tools_of,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode
from support.change_sets import raw_content
from support.in_memory_sinks import InMemoryStepResults
from support.named_ids import RUN_PROJECT_ID

if TYPE_CHECKING:
    from khoailanggraph.shared.agents.tools import AgentTool

MAX_MATCHES = 2
MAX_CHARS = 2000
MAX_EXCERPT_CHARS = 60
TOPICS = ("booking a study room", "the opening hours of a room", "a room that stays empty")


def _search_tool(max_chars: int = MAX_CHARS) -> AgentTool:
    """The search of an analysis whose raw requirements the step has just written, unsaved."""
    step = InMemoryStepResults().step()
    analysis = step.changes.create_artifact(
        RUN_PROJECT_ID,
        kinds.REQUIREMENTS_ANALYSIS,
        title="Analysis",
        content={"key_findings": [], "open_questions": []},
    )
    for topic in TOPICS:
        step.changes.add_item(analysis["artifact_id"], kinds.RAW_REQUIREMENT, raw_content(topic))
    scope = ReadScope(step.entries, RUN_PROJECT_ID, (kinds.REQUIREMENTS_ANALYSIS,))
    return entries_search(scope, "Find.", MAX_MATCHES, max_chars, MAX_EXCERPT_CHARS)


def _search(tool: AgentTool, args: dict[str, object]) -> list[str]:
    return str(tool.invoke(args)).splitlines()


def test_a_search_finds_the_items_that_the_step_has_just_written() -> None:
    lines = _search(_search_tool(), {"query": "room"})

    assert len(lines) == MAX_MATCHES + 1
    assert all("raw_requirement" in line and "room" in line.casefold() for line in lines[:-1])


def test_a_search_says_how_many_more_items_match_than_it_shows() -> None:
    lines = _search(_search_tool(), {"query": "room"})

    assert lines[-1].startswith("1 more items hold these words.")


def test_a_detailed_search_gives_each_item_whole_with_its_match() -> None:
    lines = _search(_search_tool(), {"query": "opening", "response_format": "detailed"})
    item = json.loads(lines[0])

    assert len(lines) == 1
    assert item["key"].startswith("RAW-")
    assert "opening" in item["match_excerpt"]
    assert item["matched_field"]


def test_a_search_that_finds_nothing_says_how_to_search_again() -> None:
    lines = _search(_search_tool(), {"query": "parking"})

    assert lines == [
        (
            "No item that you may read holds every word of `parking`. Search again with fewer "
            "words, without the quotes, or with a word in the language of the documents."
        )
    ]


def test_a_search_of_a_kind_that_the_role_does_not_read_fails_as_not_found() -> None:
    tool = _search_tool()

    with pytest.raises(ToolError, match="The kinds that you may search are") as raised:
        tool.invoke({"query": "room", "kinds": ["persona"]})

    assert raised.value.code is ToolErrorCode.NOT_FOUND


def test_a_search_too_long_for_its_characters_still_shows_the_best_item() -> None:
    lines = _search(_search_tool(max_chars=1), {"query": "room"})

    assert len(lines) == 2
    assert lines[1].startswith("2 more items hold these words.")


def test_the_registry_builds_the_search_with_the_limits_of_the_settings() -> None:
    settings = get_settings().agents
    step = InMemoryStepResults().step()
    scope = ReadScope(step.entries, RUN_PROJECT_ID, (kinds.REQUIREMENTS_ANALYSIS,))

    (tool,) = tools_of([RoleTool(ENTRIES_SEARCH)], StepTools(scope, settings))

    assert tool.name == ENTRIES_SEARCH
    assert f"at most {settings.read_tools_max_matches} items" in tool.description
