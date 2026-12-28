"""A step that runs again from the state it ran from before: when it succeeded then, the walk takes
back what it returned and its node does not run. A step is saved before the graph keeps the state
after it, so a walk that stops at any point goes on without writing a step twice."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
import sqlalchemy as sa
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from khoailanggraph.modules.execution.application.walk.step_boundary import StepBoundary
from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import (
    CompiledGraph,
    compile_blueprint,
)
from khoailanggraph.modules.runs.domain.run_step import RunStep
from khoailanggraph.modules.runs.infrastructure.stores.run_step_store import SqlRunStepStore
from khoailanggraph.modules.workflow import (
    BlueprintNode,
    GraphBlueprint,
    PlainEdge,
    make_initial_state,
    node_ids,
)
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.stage_name import StageName
from support.run_context import fake_run_context

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langchain_core.runnables import RunnableConfig

    from khoailanggraph.modules.workflow import NodeFunction, REState, REStateUpdate, RunContext

NOW = datetime(2026, 12, 27, tzinfo=UTC).replace(tzinfo=None)
STEP = "write"
NEXT_STEP = "review"
WRITTEN: REStateUpdate = {"routed_target": NodeId("analyst")}
THREAD: RunnableConfig = {"configurable": {"thread_id": "run-1"}}


class _Stop(BaseException):
    """The process stops: nothing of the walk catches it."""


@dataclass
class InMemorySteps:
    """The steps of one run as a walk saves them, by their key; a stop may be planned at one of
    the three points of a step."""

    graph: CompiledGraph | None = None
    succeeded: dict[int, Mapping[str, object]] = field(default_factory=dict)
    calls: list[str] = field(default_factory=list)
    stop_before_saving: set[str] = field(default_factory=set)
    stop_after_saving: set[str] = field(default_factory=set)

    def node(self, name: str) -> NodeFunction:
        def run(_state: REState, _context: RunContext) -> REStateUpdate:
            self.calls.append(name)
            if name in self.stop_before_saving:
                self.stop_before_saving.discard(name)
                raise _Stop
            return WRITTEN

        return run

    def saved_update(self) -> Mapping[str, object] | None:
        """What the step that begins returned before, found by the key in the state it begins
        from, as the walk finds it."""
        assert self.graph is not None
        began_from = self.graph.get_state(THREAD).values
        return self.succeeded.get(int(began_from.get("step_seq", 0)))

    def record(self, began_from: REState, update: REStateUpdate) -> None:
        self.succeeded[began_from.get("step_seq", 0)] = update
        if self.calls[-1] in self.stop_after_saving:
            self.stop_after_saving.discard(self.calls[-1])
            raise _Stop


def _graph(steps: InMemorySteps) -> CompiledGraph:
    graph = compile_blueprint(
        GraphBlueprint(
            nodes=(
                BlueprintNode(STEP, steps.node(STEP)),
                BlueprintNode(NEXT_STEP, steps.node(NEXT_STEP)),
            ),
            plain_edges=(
                PlainEdge(node_ids.START, STEP),
                PlainEdge(STEP, NEXT_STEP),
                PlainEdge(NEXT_STEP, node_ids.END),
            ),
            routed_edges=(),
        ),
        InMemorySaver(),
    )
    steps.graph = graph
    return graph


def _walk(steps: InMemorySteps, graph_input: REState | None) -> bool:
    """Walk the thread of the run; False when the process stopped."""
    assert steps.graph is not None
    context = fake_run_context().with_elements(StepBoundary(steps.saved_update, steps.record))
    try:
        steps.graph.invoke(graph_input, THREAD, context=context, durability="sync")
    except _Stop:
        return False
    return True


def _first_walk(steps: InMemorySteps) -> bool:
    _graph(steps)
    return _walk(steps, make_initial_state("project-1", "An idea", {}, first_run=True))


def test_a_step_that_runs_for_the_first_time_runs_its_node_and_is_saved_with_its_key() -> None:
    steps = InMemorySteps()

    assert _first_walk(steps)

    assert steps.calls == [STEP, NEXT_STEP]
    assert {key: update["step_seq"] for key, update in steps.succeeded.items()} == {0: 1, 1: 2}


def test_a_walk_that_stops_before_a_step_was_saved_runs_the_step_again() -> None:
    steps = InMemorySteps(stop_before_saving={STEP})

    assert not _first_walk(steps)
    assert _walk(steps, None)

    assert steps.calls == [STEP, STEP, NEXT_STEP]
    assert list(steps.succeeded) == [0, 1]


def test_a_walk_that_stops_after_a_step_was_saved_takes_back_what_it_returned() -> None:
    steps = InMemorySteps(stop_after_saving={STEP})

    assert not _first_walk(steps)
    assert _walk(steps, None)

    assert steps.calls == [STEP, NEXT_STEP], "the step that was saved does not run again"
    assert steps.graph is not None
    assert steps.graph.get_state(THREAD).values["step_seq"] == 2


def test_a_walk_that_stops_after_the_state_was_kept_goes_on_with_the_next_step() -> None:
    steps = InMemorySteps(stop_before_saving={NEXT_STEP})

    assert not _first_walk(steps)
    assert _walk(steps, None)

    assert steps.calls == [STEP, NEXT_STEP, NEXT_STEP]
    assert list(steps.succeeded) == [0, 1]


@pytest.fixture
def session() -> Session:
    engine = sa.create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


@pytest.fixture
def steps(session: Session) -> SqlRunStepStore:
    return SqlRunStepStore(session)


def _begun(steps: SqlRunStepStore, run_id: RunId, step_seq: int) -> RunStep:
    step = RunStep.begin(
        step_id=uuid4(),
        run_id=run_id,
        sequence=step_seq + 1,
        node=NodeId(STEP),
        agent_role=None,
        stage=StageName("analysis"),
        iteration=0,
        subject_item_id=None,
        now=NOW,
        step_seq=step_seq,
    )
    steps.add(step)
    return step


def test_the_update_of_a_step_is_found_by_its_key_once_it_succeeded(
    steps: SqlRunStepStore,
) -> None:
    run_id = RunId(uuid4())
    failed, succeeded = _begun(steps, run_id, 3), _begun(steps, run_id, 3)
    failed.fail(NOW, "the model did not answer", [])
    steps.save(failed)
    steps.keep_state(failed.id, {}, None)
    assert steps.succeeded_update(run_id, 3) is None

    succeeded.succeed(NOW, [])
    steps.save(succeeded)
    steps.keep_state(succeeded.id, {"step_seq": 4}, {"step_seq": 4})

    assert steps.succeeded_update(run_id, 3) == {"step_seq": 4}
    assert steps.succeeded_update(RunId(uuid4()), 3) is None


def test_two_steps_of_one_key_never_both_succeed(session: Session, steps: SqlRunStepStore) -> None:
    run_id = RunId(uuid4())
    first, second = _begun(steps, run_id, 2), _begun(steps, run_id, 2)
    for step in (first, second):
        step.succeed(NOW, [])

    steps.save(first)
    steps.save(second)
    with pytest.raises(IntegrityError):
        session.flush()
