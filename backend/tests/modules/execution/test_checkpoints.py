"""The states that the walks keep: the saver that the database of the application goes with, a
state that comes back from the saver as it went in, and the store that finds a state by the key of
a step."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import make_url

from khoailanggraph.modules.execution.adapters import CheckpointBackend, CheckpointSettings
from khoailanggraph.modules.execution.application.walk.graph_walker import ThreadCheckpointStore
from khoailanggraph.modules.execution.infrastructure.walk.checkpoint_savers import (
    backend_for,
    open_checkpoint_saver,
    sqlite_file_beside,
    state_serializer,
)
from khoailanggraph.modules.execution.infrastructure.walk.langgraph_graph import compile_blueprint
from khoailanggraph.modules.workflow import (
    BlueprintNode,
    GraphBlueprint,
    PlainEdge,
    make_initial_state,
    node_ids,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import AnalystVerdict
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.settings.database import DatabaseSettings
from khoailanggraph.shared.types.errors import ErrorCode
from support.run_context import fake_run_context

if TYPE_CHECKING:
    from pathlib import Path

    from langchain_core.runnables import RunnableConfig

    from khoailanggraph.modules.workflow import REState, REStateUpdate, RunContext

FIRST, SECOND = "first", "second"


@pytest.mark.parametrize(
    ("database_url", "backend"),
    [
        ("sqlite+aiosqlite:///:memory:", CheckpointBackend.MEMORY),
        ("sqlite+aiosqlite:///data/app.db", CheckpointBackend.SQLITE),
        ("postgresql+psycopg://user:secret@db/app", CheckpointBackend.POSTGRES),
    ],
)
def test_the_states_are_kept_with_the_database_of_the_application(
    database_url: str, backend: CheckpointBackend
) -> None:
    assert backend_for(CheckpointSettings(), make_url(database_url)) is backend


def test_the_backend_that_the_settings_name_wins() -> None:
    settings = CheckpointSettings(checkpoint_backend=CheckpointBackend.MEMORY)

    assert backend_for(settings, make_url("sqlite:///data/app.db")) is CheckpointBackend.MEMORY


def test_the_sqlite_file_of_the_states_is_beside_the_file_of_the_application() -> None:
    beside = sqlite_file_beside(make_url("sqlite+aiosqlite:///data/app.db"))

    assert beside.as_posix() == "data/app.checkpoints.db"


def test_a_state_comes_back_from_the_sqlite_saver_as_it_went_in(tmp_path: Path) -> None:
    state = make_initial_state("project-1", "An idea", {"parameters": {}}, first_run=True)
    state["status"] = RunStatus.INTERRUPTED
    state["checkpoint_outcomes"] = [
        {"node": NodeId("checkpoint_plan"), "option": "approve", "feedback": "", "automatic": False}
    ]
    state["step_seq"] = 3
    database = DatabaseSettings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'app.db'}")
    savers = open_checkpoint_saver(CheckpointSettings(), database)
    saver = next(savers)

    kept = saver.serde.loads_typed(saver.serde.dumps_typed(state))

    assert kept == state
    assert (tmp_path / "app.checkpoints.db").exists()
    savers.close()


def test_a_state_kept_by_an_earlier_shape_of_the_state_is_still_read() -> None:
    """A field that the state no longer has is left out, and a field that it gained since is
    absent until a step writes it."""
    store, run_id, saver = _walked_store_and_saver()
    config: RunnableConfig = {"configurable": {"thread_id": str(run_id)}}
    kept = saver.get_tuple(config)
    assert kept is not None
    earlier = {**kept.checkpoint["channel_values"], "start_at": "analyst"}
    earlier.pop("step_seq", None)
    saver.put(
        kept.config,
        {**kept.checkpoint, "id": str(uuid4()), "channel_values": earlier},
        kept.metadata,
        {},
    )

    latest = store.latest(run_id)

    assert latest is not None
    assert "start_at" not in latest.state
    assert latest.state["project_id"] == "project-1"


def _walked_store() -> tuple[ThreadCheckpointStore, RunId]:
    store, run_id, _saver = _walked_store_and_saver()
    return store, run_id


def _walked_store_and_saver() -> tuple[ThreadCheckpointStore, RunId, InMemorySaver]:
    """A store over a graph of two nodes whose run walked once to its end."""

    def node(_state: REState, _context: RunContext) -> REStateUpdate:
        return {}

    def counted(name: str) -> BlueprintNode:
        def run(state: REState, context: RunContext) -> REStateUpdate:
            return {**node(state, context), "step_seq": state.get("step_seq", 0) + 1}

        return BlueprintNode(name, run)

    saver = InMemorySaver()
    blueprint = GraphBlueprint(
        nodes=(counted(FIRST), counted(SECOND)),
        plain_edges=(
            PlainEdge(node_ids.START, FIRST),
            PlainEdge(FIRST, SECOND),
            PlainEdge(SECOND, node_ids.END),
        ),
        routed_edges=(),
    )
    graph = compile_blueprint(blueprint, saver)
    run_id = RunId(uuid4())
    state = make_initial_state("project-1", "An idea", {}, first_run=True)
    state["step_seq"] = 0
    graph.invoke(state, {"configurable": {"thread_id": str(run_id)}}, context=fake_run_context())
    return ThreadCheckpointStore(graph, saver.delete_thread, blueprint.source_into), run_id, saver


def test_the_enum_values_of_a_state_come_back_as_their_enums() -> None:
    """A value of a class that the serializer was not told of came back as its plain value."""
    state = make_initial_state("project-1", "An idea", {"parameters": {}}, first_run=True)
    state["status"] = RunStatus.FAILED
    state["response_analyst_status"] = AnalystVerdict.NEEDS_INTERVIEWS
    state["error"] = {
        "code": ErrorCode.VALIDATION_FAILED,
        "message": "The run stopped.",
        "stage": state["current_stage"],
    }
    serializer = state_serializer()

    kept = serializer.loads_typed(serializer.dumps_typed(state))

    error = kept["error"]
    assert error is not None
    assert type(kept["status"]) is RunStatus
    assert type(kept["response_analyst_status"]) is AnalystVerdict
    assert type(error["code"]) is ErrorCode


def test_the_store_finds_the_state_before_and_after_a_step_by_its_key() -> None:
    store, run_id = _walked_store()

    before = store.before_step(run_id, 1, NodeId(SECOND))
    after = store.after_step(run_id, 0)
    latest = store.latest(run_id)

    assert before is not None
    assert (before.state["step_seq"], before.next_nodes) == (1, (SECOND,))
    assert after is not None
    assert after.checkpoint_id == before.checkpoint_id
    assert latest is not None
    assert (latest.state["step_seq"], latest.next_nodes) == (2, ())


def test_a_copy_of_the_state_before_a_step_begins_another_run_that_runs_that_step_next() -> None:
    store, run_id = _walked_store()
    before = store.before_step(run_id, 1, NodeId(SECOND))
    assert before is not None
    retry = RunId(uuid4())

    forked = store.fork(before, retry, {"status": RunStatus.RUNNING, "error": None})

    assert forked.next_nodes == (SECOND,)
    assert forked.state["step_seq"] == 1
    assert forked.state["status"] == RunStatus.RUNNING
    assert store.before_step(run_id, 1, NodeId(SECOND)) == before, "the source thread is kept"


def test_a_state_that_runs_nothing_next_cannot_begin_another_run() -> None:
    store, run_id = _walked_store()
    ended = store.latest(run_id)
    assert ended is not None

    with pytest.raises(ValueError, match="cannot be copied"):
        store.fork(ended, RunId(uuid4()), {})


def test_a_forgotten_run_has_no_state_kept() -> None:
    store, run_id = _walked_store()

    store.forget(run_id)

    assert store.latest(run_id) is None
    assert store.before_step(run_id, 1, NodeId(SECOND)) is None
