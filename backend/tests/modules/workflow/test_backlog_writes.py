"""The tool with which the backlog manager writes the epics and stories of the backlog."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.artifacts.domain.content.items import DeliveryStatus
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.backlog_manager_loop import (
    backlog_drafts,
)
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.tools.read_scope import ReadScope
from khoailanggraph.modules.workflow.requirements_graph.tools.read_tools import (
    entries_coverage,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import (
    DocumentWrites,
    change_add,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode
from support.in_memory_sinks import InMemoryStepResults
from support.named_ids import RUN_PROJECT_ID

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.step.state import ItemRef

(ADD_ITEM,) = backlog_drafts()
# The most items of one call in these tests.
MAX_ITEMS = 5

_STORY_TITLE = "Take a room that nobody claimed"


def _story(ref: str, derived_from: list[str], title: str = _STORY_TITLE) -> dict[str, object]:
    return {
        "ref": ref,
        "item_type": "user_story",
        "title": title,
        "as_a": "student",
        "i_want": "to see a room as free when its booking was not claimed",
        "so_that": "I can use it",
        "acceptance_criteria": [
            {"given": "a booking without a check-in", "when": "time passes", "then": "it is free"}
        ],
        "priority": "must",
        "story_points": 3,
        "derived_from": derived_from,
        "depends_on": [],
    }


def _writes(story_status: DeliveryStatus | None = None) -> DocumentWrites:
    """A specification with one requirement, and a backlog that holds one story in the given
    state, or no story."""
    step = InMemoryStepResults().step()
    specification = step.changes.create_artifact(
        RUN_PROJECT_ID,
        kinds.REQUIREMENT_SPECIFICATION,
        title="Specification",
        content={"purpose": "", "scope": "", "out_of_scope": [], "definitions": []},
    )
    requirement = step.changes.add_item(
        specification["artifact_id"],
        kinds.SPEC_REQUIREMENT,
        {
            "title": "Release unclaimed bookings",
            "statement": "The system shall release a booking nobody checked in to.",
            "type": "functional",
            "quality_category": None,
            "priority": "must",
            "rationale": "Rooms held by absent students are the main complaint.",
            "acceptance_criteria": ["A booking without a check-in is released."],
            "fit_criterion": None,
            "verification_method": "test",
        },
    )
    backlog = step.changes.create_artifact(
        RUN_PROJECT_ID,
        kinds.PRODUCT_BACKLOG,
        title="Backlog",
        content={"product_goal": "", "prioritization_notes": None, "definition_of_done": []},
    )
    artifact_id = backlog["artifact_id"]
    known: dict[str, ItemRef] = {requirement["key"]: requirement}
    if story_status is not None:
        content = _story("old", [])
        for link_field in ("ref", "derived_from", "depends_on"):
            content.pop(link_field)
        known["story"] = step.changes.add_item(
            artifact_id, kinds.BACKLOG_ITEM, content | {"delivery_status": story_status}
        )
    current = step.entries.read_items(artifact_id)
    return DocumentWrites(
        step,
        artifact_id,
        DraftWriter(step.changes, artifact_id, current, known),
        known,
        latest_definition().documents.link_types(),
    )


def _requirement_key(writes: DocumentWrites) -> str:
    return next(
        item["key"] for item in writes.known.values() if item["kind"] == kinds.SPEC_REQUIREMENT
    )


def _write(writes: DocumentWrites, *stories: dict[str, object]) -> str:
    tool = change_add(ADD_ITEM, writes, "Write.", MAX_ITEMS)
    return str(tool.invoke({"items": list(stories)}))


def _written_status(writes: DocumentWrites, ref: str) -> object:
    return writes.step.entries.read_item(writes.known[ref]["item_id"])["content"]["delivery_status"]


def test_a_new_story_is_still_to_do() -> None:
    writes = _writes()

    _write(writes, _story("b1", [_requirement_key(writes)]))

    assert _written_status(writes, "b1") == DeliveryStatus.TODO


def test_a_story_written_again_keeps_how_far_the_team_got_with_it() -> None:
    writes = _writes(DeliveryStatus.IN_PROGRESS)
    key = writes.known["story"]["key"]

    _write(writes, _story(key, [_requirement_key(writes)], title="Take a free room at once"))

    assert _written_status(writes, key) == DeliveryStatus.IN_PROGRESS


def test_a_story_derived_from_an_unknown_key_is_refused_and_nothing_is_written() -> None:
    writes = _writes()
    before = writes.step.changes.summary()

    with pytest.raises(ToolError) as raised:
        _write(writes, _story("b1", ["AR-001"]))

    assert raised.value.code is ToolErrorCode.NOT_FOUND
    assert writes.step.changes.summary() == before


def _coverage(writes: DocumentWrites, to_kind: str = kinds.SPEC_REQUIREMENT) -> str:
    scope = ReadScope(
        writes.step.entries,
        RUN_PROJECT_ID,
        (kinds.REQUIREMENT_SPECIFICATION, kinds.PRODUCT_BACKLOG),
    )
    call = {"from_kind": kinds.BACKLOG_ITEM, "to_kind": to_kind, "link_type": kinds.DERIVED_FROM}
    return str(entries_coverage(scope, "Cover.").invoke(call))


def test_the_coverage_lists_a_requirement_until_a_story_of_the_step_is_derived_from_it() -> None:
    writes = _writes()
    key = _requirement_key(writes)

    before = _coverage(writes)
    _write(writes, _story("b1", [key]))
    after = _coverage(writes)

    assert before == f"{key} spec_requirement: Release unclaimed bookings"
    assert key not in after


def test_the_coverage_of_a_kind_without_items_fails_as_not_found() -> None:
    with pytest.raises(ToolError) as raised:
        _coverage(_writes(), to_kind="spec_requirment")

    assert raised.value.code is ToolErrorCode.NOT_FOUND
