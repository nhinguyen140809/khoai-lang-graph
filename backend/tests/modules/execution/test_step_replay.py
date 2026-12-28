"""A step that runs again from the state it ran from before: when it succeeded then, the walk takes
back what it returned and its node does not run; every step counts in `step_seq` of the state."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, cast
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from khoailanggraph.modules.execution.application.walk.step_replay import StepReplay
from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import compile_blueprint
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

    from khoailanggraph.modules.workflow import REState, REStateUpdate, RunContext

NOW = datetime(2026, 12, 27, tzinfo=UTC).replace(tzinfo=None)
STEP = "write"
WRITTEN: REStateUpdate = {"routed_target": NodeId("analyst")}


def _walk_one_step(saved: Mapping[str, object] | None) -> tuple[REState, list[str]]:
    """The state after one step whose node notes each call, with `saved` as what it returned
    before."""
    calls: list[str] = []

    def write(_state: REState, _context: RunContext) -> REStateUpdate:
        calls.append(STEP)
        return WRITTEN

    graph = compile_blueprint(
        GraphBlueprint(
            nodes=(BlueprintNode(STEP, write),),
            plain_edges=(PlainEdge(node_ids.START, STEP), PlainEdge(STEP, node_ids.END)),
            routed_edges=(),
        )
    )
    context = fake_run_context().with_elements(StepReplay(lambda: saved))
    state = make_initial_state("project-1", "An idea", {}, first_run=True)
    state["step_seq"] = 4
    return cast("REState", graph.invoke(state, context=context)), calls


def test_a_step_that_runs_for_the_first_time_runs_its_node_and_counts() -> None:
    after, calls = _walk_one_step(None)

    assert calls == [STEP]
    assert (after["routed_target"], after["step_seq"]) == ("analyst", 5)


def test_a_step_that_succeeded_before_gives_back_what_it_returned_then() -> None:
    after, calls = _walk_one_step({"routed_target": "backlog_manager", "step_seq": 5})

    assert calls == []
    assert (after["routed_target"], after["step_seq"]) == ("backlog_manager", 5)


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
