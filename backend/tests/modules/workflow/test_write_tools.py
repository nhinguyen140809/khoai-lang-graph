"""The tools with which an agent writes the items of its document with their links."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from pydantic import BaseModel

from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.analyst_loop import analysis_drafts
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import drafts_by_tool
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import (
    DocumentWrites,
    change_add,
    change_review,
    change_supersede,
    step_submit,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode
from support.change_sets import raw_content
from support.in_memory_sinks import InMemoryStepResults
from support.named_ids import RUN_PROJECT_ID

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
    from khoailanggraph.shared.agents.tools import AgentTool

# The most items of one call in these tests.
MAX_ITEMS = 5
ADD_ASSUMPTION = drafts_by_tool(analysis_drafts(()))["change_add_assumption"]


def _writes() -> DocumentWrites:
    """An analysis that holds one raw requirement, which an assumption may concern."""
    step = InMemoryStepResults().step()
    analysis = step.changes.create_artifact(
        RUN_PROJECT_ID,
        kinds.REQUIREMENTS_ANALYSIS,
        title="Analysis",
        content={"key_findings": [], "open_questions": []},
    )
    artifact_id = analysis["artifact_id"]
    raw = step.changes.add_item(artifact_id, kinds.RAW_REQUIREMENT, raw_content("booking"))
    current = step.entries.read_items(artifact_id)
    known = {raw["key"]: raw}
    return DocumentWrites(
        step,
        artifact_id,
        DraftWriter(step.changes, artifact_id, current, known),
        known,
        latest_definition().documents.link_types(),
    )


def _raw_key(writes: DocumentWrites) -> str:
    """The key of the raw requirement that the analysis holds."""
    return next(iter(writes.known))


def _assumption(ref: str, concerns: list[str]) -> dict[str, object]:
    return {
        "ref": ref,
        "title": "Rooms are free in the morning",
        "statement": "Most rooms are free before nine.",
        "reasoning": "Two students said so.",
        "impact_if_wrong": "The booking rules change.",
        "impact": 2,
        "validation_status": "unverified",
        "validation_plan": "Ask the library staff at the next interview.",
        "concerns": concerns,
    }


def _call(tool: AgentTool, args: dict[str, object]) -> str:
    return str(tool.invoke(args))


def _add(writes: DocumentWrites) -> AgentTool:
    return change_add(ADD_ASSUMPTION, writes, "Write.", MAX_ITEMS)


def _items(*drafts: dict[str, object]) -> dict[str, object]:
    return {"items": list(drafts)}


def test_an_item_is_written_with_its_links_and_its_ref_names_it_from_then_on() -> None:
    writes = _writes()

    result = _call(_add(writes), _items(_assumption("a1", [_raw_key(writes)])))

    key = writes.known["a1"]["key"]
    assert result.startswith(f"Written (assumption): a1 as {key}.")
    summary = writes.step.changes.summary()
    assert (key in summary.added, summary.links_added) == (True, 1)


def test_the_items_of_one_call_are_written_in_order_and_may_name_each_other() -> None:
    writes = _writes()
    raw_key = _raw_key(writes)

    _call(_add(writes), _items(_assumption("a1", [raw_key]), _assumption("a2", [raw_key])))

    added = writes.step.changes.summary().added
    assert added[-2:] == (writes.known["a1"]["key"], writes.known["a2"]["key"])


def test_an_item_that_is_refused_is_named_and_the_others_of_its_call_are_written() -> None:
    writes = _writes()

    with pytest.raises(ToolError) as raised:
        _call(
            _add(writes),
            _items(
                _assumption("a1", [_raw_key(writes)]),
                _assumption("a2", ["RR-404"]),
                _assumption("a3", [_raw_key(writes)]),
            ),
        )

    assert "a1 as" in raised.value.message
    assert "a3 as" in raised.value.message
    assert "Item 2 (ref a2) was not written" in raised.value.message
    assert {"a1", "a3"} <= set(writes.known)
    assert "a2" not in writes.known


def _morning_only(draft: ItemDraft) -> ItemDraft:
    """A preparation that refuses the drafts of ref `a2` and writes the others with a new title."""
    if draft.ref == "a2":
        raise ToolError(ToolErrorCode.INVALID_ARGUMENT, "Not a morning room.")
    return draft.model_copy(update={"title": "Rooms are free before nine"})


def test_a_draft_that_its_preparation_refuses_is_named_and_the_others_are_written_prepared() -> (
    None
):
    writes = _writes()
    prepared_kind = replace(ADD_ASSUMPTION, preparation=_morning_only)
    raw_key = _raw_key(writes)

    with pytest.raises(ToolError) as raised:
        _call(
            change_add(prepared_kind, writes, "Write.", MAX_ITEMS),
            _items(_assumption("a1", [raw_key]), _assumption("a2", [raw_key])),
        )

    assert "Item 2 (ref a2) was not written. Not a morning room." in raised.value.message
    (written,) = [
        item
        for item in writes.step.entries.read_items(writes.artifact_id)
        if item["key"] == writes.known["a1"]["key"]
    ]
    assert (written["content"]["title"], "a2" in writes.known) == (
        "Rooms are free before nine",
        False,
    )


def test_a_call_holds_at_most_the_items_of_its_limit() -> None:
    writes = _writes()
    drafts = [_assumption(f"a{number}", [_raw_key(writes)]) for number in range(MAX_ITEMS + 1)]

    with pytest.raises(ValueError, match="items"):
        _call(_add(writes), _items(*drafts))


def test_a_link_to_a_key_that_no_item_has_writes_nothing_and_says_so() -> None:
    writes = _writes()
    before = writes.step.changes.summary()

    with pytest.raises(ToolError) as raised:
        _call(_add(writes), _items(_assumption("a1", ["RR-404"])))

    assert raised.value.code is ToolErrorCode.NOT_FOUND
    assert "RR-404" in raised.value.message
    assert writes.step.changes.summary() == before
    assert "a1" not in writes.known


def test_a_link_that_breaks_a_rule_writes_nothing_and_says_which_rule() -> None:
    writes = _writes()
    _call(_add(writes), _items(_assumption("a1", [_raw_key(writes)])))
    before = writes.step.changes.summary()

    with pytest.raises(ToolError) as raised:
        # An assumption concerns a requirement, not another assumption.
        _call(_add(writes), _items(_assumption("a2", ["a1"])))

    assert raised.value.code is ToolErrorCode.RULE_VIOLATION
    assert writes.step.changes.summary() == before


def test_each_item_that_a_call_writes_is_a_note_with_its_title_and_a_refused_one_is_not() -> None:
    writes = _writes()
    first, refused, last = (
        _assumption("a1", [_raw_key(writes)]),
        _assumption("a2", ["RR-404"]),
        {**_assumption("a3", [_raw_key(writes)]), "title": "Rooms close at night"},
    )

    with pytest.raises(ToolError):
        _call(_add(writes), _items(first, refused, last))

    tool = "change_add_assumption"
    assert writes.step.notes == [
        {"kind": "tool", "text": "Rooms are free in the morning", "tool": tool},
        {"kind": "tool", "text": "Rooms close at night", "tool": tool},
    ]


def test_the_items_that_a_call_drops_are_notes_with_their_titles() -> None:
    writes = _writes()

    _call(change_supersede(writes, "Drop."), {"keys": [_raw_key(writes)]})

    assert writes.step.notes == [{"kind": "tool", "text": "booking", "tool": "change_supersede"}]


def test_items_are_dropped_together_or_not_at_all() -> None:
    writes = _writes()
    tool = change_supersede(writes, "Drop.")

    with pytest.raises(ToolError) as raised:
        _call(tool, {"keys": [_raw_key(writes), "RR-404"]})
    assert raised.value.code is ToolErrorCode.NOT_FOUND
    assert _raw_key(writes) in writes.current_items()

    _call(tool, {"keys": [_raw_key(writes)]})
    assert _raw_key(writes) not in writes.current_items()


def test_the_review_lists_what_the_step_wrote() -> None:
    writes = _writes()
    _call(_add(writes), _items(_assumption("a1", [_raw_key(writes)])))

    lines = _call(change_review(writes, "Review."), {}).splitlines()

    assert lines[0] == f"added: {_raw_key(writes)}, {writes.known['a1']['key']}"
    assert lines[-1] == "links added: 1"


def test_a_topic_that_the_plan_does_not_have_is_refused_before_anything_is_written() -> None:
    writes = _writes()
    add_raw = drafts_by_tool(analysis_drafts(("booking", "payment")))["change_add_raw_requirement"]
    tool = change_add(add_raw, writes, "Write.", MAX_ITEMS)
    before = writes.step.changes.summary()

    with pytest.raises(ToolError) as raised:
        _call(
            tool,
            _items(
                {
                    "ref": "r1",
                    "title": "Free rooms again",
                    "statement": "Rooms of people who do not come should be free again.",
                    "topic": "parking",
                    "stated_by": "PER-001",
                    "evidenced_by": [{"message": "PER-001#4", "target_quote": "never show up"}],
                }
            ),
        )

    assert raised.value.code is ToolErrorCode.INVALID_ARGUMENT
    assert "booking | payment" in raised.value.message
    assert writes.step.changes.summary() == before


class _Submission(BaseModel):
    """Hand in."""

    summary: str


def test_the_work_is_refused_while_the_document_lacks_a_kind_that_the_step_must_write() -> None:
    writes = _writes()
    submit = step_submit(_Submission, "Hand in.", writes, (kinds.RAW_REQUIREMENT, kinds.ASSUMPTION))

    with pytest.raises(ToolError) as raised:
        _call(submit, {"summary": "Done."})
    assert (raised.value.code, kinds.ASSUMPTION in raised.value.message) == (
        ToolErrorCode.RULE_VIOLATION,
        True,
    )

    _call(_add(writes), _items(_assumption("a1", [_raw_key(writes)])))
    assert _call(submit, {"summary": "Done."}) == "Handed in."
