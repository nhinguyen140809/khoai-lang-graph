"""The machinery a run relies on, proven over HTTP and the store: repeated requests, restarts and
the links that agents write."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.features.artifacts.models import ArtifactItemRow, TraceLinkRow
from khoailanggraph.features.runs.executor import recover_runs
from khoailanggraph.features.runs.models import RunRow
from khoailanggraph.platform.db import make_sync_session_factory
from test_api_executor import _send, _thread, app, client

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient

__all__ = ["app", "client"]


class _Crash(BaseException):
    """The process dying in the middle of a step: nothing of the walk catches it."""


async def test_a_step_lost_at_a_restart_leaves_none_of_its_writes(
    client: AsyncClient, app: FastAPI
) -> None:
    """The walk commits what a node wrote before each call to the model, so a process that dies
    inside the analyst leaves raw requirements behind; the restart fails the run and puts the
    project back to how it was before the step."""
    thread_id = await _thread(client)

    def crash(sink: Any, *_args: Any, **_kwargs: Any) -> None:
        # The process dies after the walk committed the first writes and before the step ends.
        sink.session.commit()
        raise _Crash

    crashed = False
    with patch.object(nodes, "_supersede_each", crash):
        try:
            await _send(client, thread_id, [])
        except BaseException as exc:  # noqa: BLE001 - the crash is the point of the test
            crashed = "_Crash" in repr(exc) or isinstance(exc, _Crash)
    assert crashed
    engine = app.state.sync_engine
    with make_sync_session_factory(engine)() as session:
        run = session.scalars(select(RunRow)).one()
        assert run.status == "running"
        half = session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.kind == "raw_requirement", ArtifactItemRow.deleted_at.is_(None)
            )
        ).all()
        assert half, "the crash left the first raw requirement in the store"

    recover_runs(engine)

    with make_sync_session_factory(engine)() as session:
        run = session.scalars(select(RunRow)).one()
        assert run.status == "failed"
        assert run.error_code == "server_restarted"
        live = session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.kind == "raw_requirement", ArtifactItemRow.deleted_at.is_(None)
            )
        ).all()
        assert live == []


async def test_every_link_an_agent_writes_names_its_step(client: AsyncClient, app: FastAPI) -> None:
    """A retry and a restart take away the links of the steps they undo by the step that wrote
    them, so a link of an agent without its step would outlive the items it joins."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, []))["run"]
    assert run["status"] == "succeeded"

    with make_sync_session_factory(app.state.sync_engine)() as session:
        links = session.scalars(
            select(TraceLinkRow).where(TraceLinkRow.created_by_run_id.is_not(None))
        ).all()
    assert links
    assert [link.id for link in links if link.created_by_step_id is None] == []
