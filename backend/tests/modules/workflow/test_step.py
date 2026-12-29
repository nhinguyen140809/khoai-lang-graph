"""A node in its step: what it is handed, and the result that it hands back to the run."""

from __future__ import annotations

import inspect
from dataclasses import replace
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.change_sets.changes import ArtifactCreated
from khoailanggraph.modules.workflow import StageName, StepStatus
from khoailanggraph.modules.workflow.application.run_context import WorkflowVersion
from khoailanggraph.modules.workflow.requirements_graph.definition import node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.kinds import (
    RESEARCH_CORPUS,
    VALIDATION_REPORT,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation import rework_elicitation
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import writers_of
from khoailanggraph.modules.workflow.requirements_graph.nodes import intent_router
from khoailanggraph.modules.workflow.requirements_graph.nodes.validation_pass import (
    REWRITTEN_AFTER_VALIDATION,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
    StepContext,
    safe_node,
    safe_reading_node,
)
from support.in_memory_sinks import InMemoryStepResults
from support.run_context import fake_run_context
from support.scripted_run import run_state

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow import REState, REStateUpdate, RunContext
    from khoailanggraph.modules.workflow.application.step_result import Note

NOTE = {"kind": "finding", "text": "The plan has two topics."}


def test_a_node_that_only_reads_is_given_no_way_to_write() -> None:
    given: list[ReadingStep] = []

    @safe_reading_node(node_ids.INTENT_ROUTER)
    def reads(state: REState, context: RunContext, step: ReadingStep) -> REStateUpdate:
        given.append(step)
        return {}

    reads(run_state(), fake_run_context())

    (step,) = given
    assert not isinstance(step, StepContext)
    assert not hasattr(step, "changes")


def test_the_nodes_that_write_no_document_are_given_a_step_that_only_reads() -> None:
    for node in (intent_router.intent_router_node, rework_elicitation.rework_elicitation_node):
        step = inspect.signature(inspect.unwrap(node)).parameters["step"]
        assert step.annotation is ReadingStep, node.__name__


def test_a_step_hands_back_what_it_wrote_and_said_and_sends_its_notes_at_once() -> None:
    steps = InMemoryStepResults()
    sent: list[Sequence[Note]] = []

    @safe_node(node_ids.CORPUS_BUILDER)
    def writes(state: REState, context: RunContext, step: StepContext) -> REStateUpdate:
        step.add_notes([NOTE])
        assert sent == [[NOTE]], "a note is sent before the step ends"
        step.changes.create_artifact(
            str(state["project_id"]),
            RESEARCH_CORPUS,
            title="Research corpus",
            content={"selection_rationale": "The two guides of the library."},
        )
        step.add_report("I gathered the documents.")
        return {"current_stage": StageName("planning")}

    update = writes(run_state(), replace(fake_run_context(steps), note_stream=sent.append))

    (result,) = steps.results
    assert result.status == StepStatus.SUCCEEDED, update
    assert result.state_update == update == {"current_stage": "planning"}
    assert [type(change) for change in result.changes.changes] == [ArtifactCreated]
    assert result.reports == ("I gathered the documents.",)
    assert result.notes == (NOTE,)


def test_a_step_that_fails_hands_back_a_failure_and_its_update_drains_the_run() -> None:
    steps = InMemoryStepResults()

    @safe_node(node_ids.PLANNER)
    def breaks(state: REState, context: RunContext, step: StepContext) -> REStateUpdate:
        step.add_report("I am about to fail.")
        msg = "no model answered"
        raise RuntimeError(msg)

    update = breaks(run_state(), fake_run_context(steps))

    (result,) = steps.results
    assert result.status == StepStatus.FAILED
    assert update["status"] == "failed"
    assert result.state_update == update
    assert result.reports == ("I am about to fail.",), "the run drops it with the changes"


def test_a_step_that_writes_a_kind_its_role_does_not_declare_fails() -> None:
    steps = InMemoryStepResults()

    @safe_node(node_ids.PLANNER)
    def strays(state: REState, context: RunContext, step: StepContext) -> REStateUpdate:
        step.changes.create_artifact(
            str(state["project_id"]),
            RESEARCH_CORPUS,
            title="Research corpus",
            content={"selection_rationale": "The planner gathers no documents."},
        )
        return {}

    update = strays(run_state(), fake_run_context(steps))

    (result,) = steps.results
    assert result.status == StepStatus.FAILED
    assert "planner writes research_corpus" in str(update["error"])
    assert result.changes.changes == (), "the change was not made"


def test_a_step_that_reads_a_kind_its_role_does_not_declare_fails() -> None:
    steps = InMemoryStepResults()

    @safe_reading_node(node_ids.INTENT_ROUTER)
    def peeks(state: REState, context: RunContext, step: ReadingStep) -> REStateUpdate:
        step.entries.read_artifact(str(state["project_id"]), VALIDATION_REPORT)
        return {}

    update = peeks(run_state(), fake_run_context(steps))

    assert steps.results[0].status == StepStatus.FAILED
    assert "intent_router reads validation_report" in str(update["error"])


def test_a_step_reads_what_the_definition_of_its_run_allows_and_not_the_latest() -> None:
    """The planner of version 2 reads only the plan; version 1 declares no reads, so a run that
    froze version 1 lets its planner read any kind."""

    @safe_node(node_ids.PLANNER)
    def peeks(state: REState, context: RunContext, step: StepContext) -> REStateUpdate:
        step.entries.read_artifact(str(state["project_id"]), RESEARCH_CORPUS)
        return {}

    latest, frozen = InMemoryStepResults(), InMemoryStepResults()
    peeks(run_state(), fake_run_context(latest))
    peeks(run_state(), fake_run_context(frozen).with_elements(WorkflowVersion(1)))

    assert [result.status for result in latest.results] == [StepStatus.FAILED]
    assert [result.status for result in frozen.results] == [StepStatus.SUCCEEDED]


def test_a_failed_validation_goes_to_the_steps_that_write_what_it_checked() -> None:
    assert writers_of(REWRITTEN_AFTER_VALIDATION, latest_definition()) == [
        "requirement_engineer",
        "backlog_manager",
    ]
