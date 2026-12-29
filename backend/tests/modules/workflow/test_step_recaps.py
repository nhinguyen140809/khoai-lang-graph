"""What a step remembers of the earlier steps: the recap it leaves, the roles whose recaps it
reads, and the part of its brief that tells them."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast
from uuid import UUID

from khoailanggraph.modules.workflow import DirectiveSource, RecapRecord
from khoailanggraph.modules.workflow.domain.role_memory import (
    AgentNoteLimits,
    RecapScope,
    RoleMemory,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_recaps import (
    leaves_recap,
    recap_of,
    steps_of_run,
    what_you_did,
)
from khoailanggraph.modules.workflow.requirements_graph.step.task_brief import brief_of
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ItemId
from khoailanggraph.shared.kernel.step_recap import (
    AgentNote,
    AgentNoteKind,
    RecapItem,
    StepReason,
    StepRecap,
)
from support.change_sets import raw_content
from support.in_memory_sinks import InMemoryDirectiveSink, InMemoryStepResults
from support.named_ids import RUN_PROJECT_ID

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.workflow import ArtifactDirectiveRecord, REState

HEADING = "What the earlier steps did"
HANDLED_HEADING = "Asked before in this run and already done"
ENGINEER = AgentRole("requirement_engineer")


def _directive(directive_id: str, source: DirectiveSource) -> ArtifactDirectiveRecord:
    return cast(
        "ArtifactDirectiveRecord",
        {"id": directive_id, "source": source, "instruction": f"do {directive_id}"},
    )


def _record(sequence: int, recap: StepRecap, *, in_this_run: bool = True) -> RecapRecord:
    return RecapRecord(
        step_id=f"step-{sequence}",
        agent_role=ENGINEER,
        sequence=sequence,
        in_this_run=in_this_run,
        recap=recap,
    )


def _two_raw_requirements_one_deleted() -> tuple[ChangeSet, str, str]:
    """The changes of a step that added two raw requirements and deleted the first."""
    results = InMemoryStepResults()
    step = results.step()
    analysis = step.changes.create_artifact(
        RUN_PROJECT_ID,
        kinds.REQUIREMENTS_ANALYSIS,
        title="Analysis",
        content={"key_findings": [], "open_questions": []},
    )
    first = step.changes.add_item(
        analysis["artifact_id"], kinds.RAW_REQUIREMENT, raw_content("booking")
    )
    second = step.changes.add_item(
        analysis["artifact_id"], kinds.RAW_REQUIREMENT, raw_content("offline")
    )
    results.changes.delete_item(ItemId(UUID(first["item_id"])))
    return results.changes, first["key"], second["key"]


def test_a_recap_holds_why_the_step_ran_what_it_took_in_and_the_items_it_wrote() -> None:
    changes, first, second = _two_raw_requirements_one_deleted()
    new = [_directive("d-1", DirectiveSource.REVIEW_FEEDBACK)]

    recap = recap_of(new, 1, changes)

    assert (recap.reason, recap.iteration, recap.directive_ids) == (
        StepReason.REVIEW,
        1,
        ("d-1",),
    )
    assert recap.created == (RecapItem(first, "booking"), RecapItem(second, "offline"))
    assert recap.deleted == (RecapItem(first, "booking"),)


def test_a_step_that_took_in_no_directive_ran_to_start() -> None:
    changes, _, _ = _two_raw_requirements_one_deleted()

    assert recap_of([], 0, changes).reason is StepReason.START
    assert recap_of([_directive("d", DirectiveSource.VALIDATION)], 0, changes).reason is (
        StepReason.REWORK
    )


def test_the_earlier_steps_are_told_newest_first_with_what_they_took_in() -> None:
    first = StepRecap(
        reason=StepReason.START, iteration=0, created=(RecapItem("REQ-001", "Offline mode"),)
    )
    second = StepRecap(
        reason=StepReason.REVIEW,
        iteration=1,
        directive_ids=("d-1",),
        changed=(RecapItem("REQ-001", "REQ-001"),),
    )

    told = what_you_did(
        [_record(1, first, in_this_run=False), _record(4, second)], {"d-1": "Name the window."}
    )

    assert told.index('"step": 4') < told.index('"step": 1')
    assert '"took_in": ["Name the window."]' in told
    assert '"run": "earlier"' in told
    assert '"created": ["Offline mode (REQ-001)"]' in told
    assert '"changed": ["REQ-001"]' in told


def test_a_step_that_took_in_nothing_and_wrote_nothing_is_not_told() -> None:
    assert what_you_did([_record(1, StepRecap(reason=StepReason.START, iteration=0))], {}) == ""


def test_the_brief_tells_the_earlier_steps_in_place_of_the_directives_received_before() -> None:
    sink = InMemoryDirectiveSink()
    done = sink.create_directive(
        "run-1",
        "rework",
        target_node=node_ids.REQUIREMENT_ENGINEER,
        source=DirectiveSource.REVIEW_FEEDBACK,
        iteration=0,
        instruction="Name the booking window.",
        items=[],
    )
    sink.rows[-1]["consumed_by_step_id"] = "step-1"
    state = cast("REState", {"rework_directives": [done], "checkpoint_outcomes": []})
    recap = StepRecap(reason=StepReason.REVIEW, iteration=1, directive_ids=(done,))

    told = brief_of(node_ids.REQUIREMENT_ENGINEER, state, sink, [_record(3, recap)]).instruction(
        "Work offline."
    )

    assert told.index("Work offline.") < told.index(HEADING) < told.index("Name the booking")
    assert HANDLED_HEADING not in told


def test_a_role_reads_the_recaps_of_the_roles_that_write_what_it_reads() -> None:
    roles = latest_definition().roles
    entries = roles.agent_roles()

    readers = [role for role in entries if roles.memory_of(role).recap_scope is RecapScope.UPSTREAM]

    assert readers
    for role in readers:
        reads = set(entries[role].get("reads", []))
        recap_roles = roles.recap_roles(role)
        assert (role in recap_roles) is (roles.conversation_of(role) is None)
        for other in recap_roles:
            assert other == role or reads & set(entries[other].get("writes", []))


def test_the_turns_of_a_conversation_leave_no_recap_and_none_is_read_of_them() -> None:
    roles = latest_definition().roles
    talking = [role for role in roles.agent_roles() if roles.conversation_of(role) is not None]

    assert talking
    for role in talking:
        node = next(
            node_id
            for node_id, spec in latest_definition().graph.nodes().items()
            if spec.get("agent_role") == role
        )
        assert not leaves_recap(node, latest_definition())
        for reader in roles.agent_roles():
            assert role not in roles.recap_roles(reader)


def test_a_role_without_memory_reads_its_own_recaps_and_those_of_the_last_run() -> None:
    roles = latest_definition().roles
    miner = AgentRole("stakeholder_miner")

    assert roles.memory_of(miner) == RoleMemory()
    assert roles.recap_roles(miner) == [miner]
    assert RoleMemory().previous_runs == 1
    assert RoleMemory().agent_notes.kept([AgentNote(AgentNoteKind.REASON, "Kept.")]) == ()


def test_the_first_notes_of_the_agent_are_kept_each_shortened_at_a_word() -> None:
    limits = AgentNoteLimits(max_notes=2, max_chars=20)
    notes = [
        AgentNote(AgentNoteKind.REASON, "   "),
        AgentNote(AgentNoteKind.LEFT_UNDONE, "The booking window of the library is open."),
        AgentNote(AgentNoteKind.CHECK_NEXT, "Check REQ-002."),
        AgentNote(AgentNoteKind.REASON, "Dropped."),
    ]

    kept = limits.kept(notes)

    assert [note.kind for note in kept] == [AgentNoteKind.LEFT_UNDONE, AgentNoteKind.CHECK_NEXT]
    assert len(kept[0].text) <= limits.max_chars
    assert kept[1].text == "Check REQ-002."


def test_the_notes_of_an_earlier_step_are_told_with_it() -> None:
    recap = StepRecap(
        reason=StepReason.START,
        iteration=0,
        created=(RecapItem("REQ-001", "Offline mode"),),
        agent_notes=(AgentNote(AgentNoteKind.CHECK_NEXT, "Check REQ-001 with the staff."),),
    )

    told = what_you_did([_record(1, recap)], {})

    assert '"notes": ["check_next: Check REQ-001 with the staff."]' in told


def test_the_steps_of_the_run_are_told_without_the_notes_of_their_agents() -> None:
    recap = StepRecap(
        reason=StepReason.START,
        iteration=0,
        created=(RecapItem("REQ-001", "Offline mode"),),
        agent_notes=(AgentNote(AgentNoteKind.CHECK_NEXT, "Check REQ-001 with the staff."),),
    )

    told = steps_of_run([_record(1, recap)], {})

    assert "Offline mode" in told
    assert "Check REQ-001" not in told
    assert steps_of_run([_record(1, StepRecap(reason=StepReason.START, iteration=0))], {}) == ""


def test_the_router_reads_every_step_of_the_run() -> None:
    roles = latest_definition().roles
    router = AgentRole("intent_router")
    others = [
        role
        for role in roles.agent_roles()
        if role != router and roles.conversation_of(role) is None
    ]

    assert roles.memory_of(router).recap_scope is RecapScope.RUN
    assert roles.recap_roles(router) == [router, *others]
