"""The store of the states of a run and the walker of its graph, as the walk of a run uses them:
the store over the graph library and the store in memory keep the same contract, and a walk asks
the walker for a new thread, a decision or the thread as it stopped."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest

from khoailanggraph.modules.execution.application.walk.walk_execution import walk_events
from khoailanggraph.modules.execution.application.walk.workflow_walker import (
    NodeStarting,
    WalkStart,
)
from khoailanggraph.modules.workflow import make_initial_state, node_ids
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_status import RunStatus
from support.run_context import fake_run_context
from support.walk_doubles import FakeWorkflowWalker, InMemoryCheckpointStore, WalkCall
from support.walked_stores import FIRST, SECOND, walked_store

if TYPE_CHECKING:
    from khoailanggraph.modules.execution.application.walk.checkpoints import CheckpointStore

STORES = ("langgraph", "in_memory")


def _in_memory_walked_store() -> tuple[CheckpointStore, RunId]:
    """The states that a walk of the graph of two nodes keeps, from its input to its end."""
    store, run_id = InMemoryCheckpointStore(), RunId(uuid4())
    state = make_initial_state("project-1", "An idea", {}, first_run=True)
    store.keep(run_id, {**state, "step_seq": 0}, node_ids.START)
    store.keep(run_id, {**state, "step_seq": 0}, FIRST)
    store.keep(run_id, {**state, "step_seq": 1}, SECOND)
    store.keep(run_id, {**state, "step_seq": 2})
    return store, run_id


@pytest.fixture(params=STORES)
def walked(request: pytest.FixtureRequest) -> tuple[CheckpointStore, RunId]:
    return walked_store() if request.param == "langgraph" else _in_memory_walked_store()


def test_the_store_finds_the_state_before_and_after_a_step_by_its_key(
    walked: tuple[CheckpointStore, RunId],
) -> None:
    store, run_id = walked

    before = store.before_step(run_id, 1, NodeId(SECOND))
    after = store.after_step(run_id, 0)
    latest = store.latest(run_id)

    assert before is not None
    assert (before.state["step_seq"], before.next_nodes) == (1, (SECOND,))
    assert after is not None
    assert after.checkpoint_id == before.checkpoint_id
    assert latest is not None
    assert (latest.state["step_seq"], latest.next_nodes) == (2, ())
    assert store.get(run_id, before.checkpoint_id) == before
    assert store.history(run_id)[0] == latest, "the history comes newest first"


def test_a_copy_of_the_state_before_a_step_begins_another_run_that_runs_that_step_next(
    walked: tuple[CheckpointStore, RunId],
) -> None:
    store, run_id = walked
    before = store.before_step(run_id, 1, NodeId(SECOND))
    assert before is not None

    forked = store.fork(before, RunId(uuid4()), {"status": RunStatus.RUNNING, "error": None})

    assert forked.next_nodes == (SECOND,)
    assert forked.state["step_seq"] == 1
    assert forked.state["status"] == RunStatus.RUNNING
    assert store.before_step(run_id, 1, NodeId(SECOND)) == before, "the source thread is kept"


def test_a_state_that_runs_nothing_next_cannot_begin_another_run(
    walked: tuple[CheckpointStore, RunId],
) -> None:
    store, run_id = walked
    ended = store.latest(run_id)
    assert ended is not None

    with pytest.raises(ValueError, match="cannot be copied"):
        store.fork(ended, RunId(uuid4()), {})


def test_a_forgotten_run_has_no_state_kept(walked: tuple[CheckpointStore, RunId]) -> None:
    store, run_id = walked

    store.forget(run_id)

    assert store.latest(run_id) is None
    assert store.before_step(run_id, 1, NodeId(SECOND)) is None


@pytest.mark.parametrize(
    ("begins_thread", "decision_id", "method"),
    [
        (True, None, "start"),
        (False, "decision-1", "resume"),
        (False, None, "continue_after_stop"),
    ],
)
def test_a_walk_asks_the_walker_for_what_its_start_names(
    *, begins_thread: bool, decision_id: str | None, method: str
) -> None:
    state = make_initial_state("project-1", "An idea", {}, first_run=True)
    walker = FakeWorkflowWalker(script=(NodeStarting(NodeId(FIRST)),))
    run_id = RunId(uuid4())
    start = WalkStart(state=state, begins_thread=begins_thread, decision_id=decision_id)

    events = list(walk_events(walker, start, run_id, fake_run_context()))

    assert events == [NodeStarting(NodeId(FIRST))]
    assert walker.calls == [
        WalkCall(
            method,
            run_id,
            decision_id=decision_id,
            initial=state if begins_thread else None,
        )
    ]
