"""The states that the walks keep: the saver that the database of the application goes with, a
state that comes back from the saver as it went in, and the store that finds a state by the key of
a step."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
from sqlalchemy import make_url

from khoailanggraph.modules.execution.adapters import (
    CheckpointBackend,
    CheckpointSaverFactory,
    CheckpointSettings,
)
from khoailanggraph.modules.execution.infrastructure.walk.checkpoint_savers import (
    backend_for,
    sqlite_file_beside,
    state_serializer,
)
from khoailanggraph.modules.workflow import (
    make_initial_state,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import AnalystVerdict
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.settings.database import DatabaseSettings
from khoailanggraph.shared.types.errors import ErrorCode
from support.walked_stores import walked_store_and_saver

if TYPE_CHECKING:
    from pathlib import Path

    from langchain_core.runnables import RunnableConfig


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
        {
            "node": NodeId("checkpoint_personas"),
            "option": "approve",
            "feedback": "",
            "automatic": False,
        }
    ]
    state["step_seq"] = 3
    database = DatabaseSettings(database_url=f"sqlite+aiosqlite:///{tmp_path / 'app.db'}")
    savers = CheckpointSaverFactory(CheckpointSettings(), database).open()
    saver = next(savers)

    kept = saver.serde.loads_typed(saver.serde.dumps_typed(state))

    assert kept == state
    assert (tmp_path / "app.checkpoints.db").exists()
    savers.close()


def test_a_state_kept_by_an_earlier_shape_of_the_state_is_still_read() -> None:
    """A field that the state no longer has is left out, and a field that it gained since is
    absent until a step writes it."""
    store, run_id, saver = walked_store_and_saver()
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


def test_the_states_of_a_run_are_kept_in_the_order_of_their_times() -> None:
    store, run_id, _ = walked_store_and_saver()

    times = [kept.kept_at for kept in store.history(run_id)]

    assert times
    assert all(time.tzinfo is not None for time in times)
    assert times == sorted(times, reverse=True)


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
