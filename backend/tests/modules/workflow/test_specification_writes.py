"""The tool with which the requirement engineer writes the requirements of the specification."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest

from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.requirement_engineer_loop import (
    specification_drafts,
)
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import (
    DocumentWrites,
    change_add,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode
from support.in_memory_sinks import InMemoryStepResults
from support.named_ids import RUN_PROJECT_ID

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
    from khoailanggraph.modules.workflow.requirements_graph.step.state import ItemRef
    from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import DraftKind
    from khoailanggraph.shared.agents.tools import AgentTool

(ADD_REQUIREMENT,) = specification_drafts()
# The most items of one call in these tests.
MAX_ITEMS = 5


def _writes() -> DocumentWrites:
    """An analysis with one analyzed requirement and one latent need, and an empty
    specification."""
    step = InMemoryStepResults().step()
    analysis = step.changes.create_artifact(
        RUN_PROJECT_ID,
        kinds.REQUIREMENTS_ANALYSIS,
        title="Analysis",
        content={"key_findings": [], "open_questions": []},
    )
    analyzed = step.changes.add_item(
        analysis["artifact_id"],
        kinds.ANALYZED_REQUIREMENT,
        {
            "title": "Release unclaimed bookings",
            "statement": "The system shall release a booking nobody checked in to.",
            "type": "functional",
            "quality_category": None,
            "priority": "must",
            "rationale": "Rooms held by absent students are the main complaint.",
        },
    )
    latent = step.changes.add_item(
        analysis["artifact_id"],
        kinds.LATENT_NEED,
        {
            "title": "Trust in the room list",
            "description": "Students want to trust that a free room is free.",
            "reasoning": "Two students walked to rooms that were taken.",
            "confidence": "medium",
            "disposition": "open",
        },
    )
    specification = step.changes.create_artifact(
        RUN_PROJECT_ID,
        kinds.REQUIREMENT_SPECIFICATION,
        title="Specification",
        content={"purpose": "", "scope": "", "out_of_scope": [], "definitions": []},
    )
    artifact_id = specification["artifact_id"]
    known: dict[str, ItemRef] = {analyzed["key"]: analyzed, latent["key"]: latent}
    return DocumentWrites(
        step,
        artifact_id,
        DraftWriter(step.changes, artifact_id, [], known),
        known,
        latest_definition().documents.link_types(),
    )


def _requirement(
    ref: str, derived_from: list[str], depends_on: list[str] | None = None
) -> dict[str, object]:
    return {
        "ref": ref,
        "title": f"Requirement {ref}",
        "statement": "The system shall release a booking nobody checked in to.",
        "type": "functional",
        "quality_category": None,
        "priority": "must",
        "rationale": "Rooms held by absent students are the main complaint.",
        "acceptance_criteria": ["A booking without a check-in is released."],
        "fit_criterion": None,
        "verification_method": "test",
        "derived_from": derived_from,
        "depends_on": depends_on or [],
    }


def _add(spec: DraftKind, writes: DocumentWrites) -> AgentTool:
    return change_add(spec, writes, "Write.", MAX_ITEMS)


def _write(tool: AgentTool, *requirements: dict[str, object]) -> str:
    return str(tool.invoke({"items": list(requirements)}))


def _key(writes: DocumentWrites, kind: str) -> str:
    """The key of the item of the analysis of a kind."""
    return next(item["key"] for item in writes.known.values() if item["kind"] == kind)


def test_a_requirement_derived_from_a_latent_need_is_refused_and_nothing_is_written() -> None:
    writes = _writes()
    tool = _add(ADD_REQUIREMENT, writes)
    before = writes.step.changes.summary()

    with pytest.raises(ToolError) as raised:
        _write(tool, _requirement("s1", [_key(writes, kinds.LATENT_NEED)]))

    assert raised.value.code is ToolErrorCode.RULE_VIOLATION
    assert writes.step.changes.summary() == before


def test_a_requirement_depends_on_one_that_an_earlier_call_wrote() -> None:
    writes = _writes()
    tool = _add(ADD_REQUIREMENT, writes)
    analyzed = _key(writes, kinds.ANALYZED_REQUIREMENT)

    _write(tool, _requirement("s1", [analyzed]))
    _write(tool, _requirement("s2", [analyzed], depends_on=["s1"]))

    assert writes.step.changes.summary().links_added == 3


def test_a_requirement_depends_on_one_before_it_in_the_same_call() -> None:
    writes = _writes()
    analyzed = _key(writes, kinds.ANALYZED_REQUIREMENT)

    _write(
        _add(ADD_REQUIREMENT, writes),
        _requirement("s1", [analyzed]),
        _requirement("s2", [analyzed], depends_on=["s1"]),
    )

    assert writes.step.changes.summary().links_added == 3


def test_the_revision_of_a_kind_changes_the_drafts_of_a_call_at_once_before_they_are_written() -> (
    None
):
    revised_calls: list[int] = []

    def raised_priority(drafts: Sequence[ItemDraft]) -> list[ItemDraft]:
        revised_calls.append(len(drafts))
        return [draft.model_copy(update={"priority": "should"}) for draft in drafts]

    writes = _writes()
    analyzed = _key(writes, kinds.ANALYZED_REQUIREMENT)

    _write(
        _add(replace(ADD_REQUIREMENT, revision=raised_priority), writes),
        _requirement("s1", [analyzed]),
        _requirement("s2", [analyzed]),
    )

    priorities = [
        writes.step.entries.read_item(writes.known[ref]["item_id"])["content"]["priority"]
        for ref in ("s1", "s2")
    ]
    assert priorities == ["should", "should"]
    assert revised_calls == [2]
