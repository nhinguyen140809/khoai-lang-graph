"""The machinery a run relies on, proven over HTTP and the store: repeated requests, restarts and
the links that agents write."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.features.artifacts.models import ArtifactItemRow, ArtifactRow, TraceLinkRow
from khoailanggraph.features.artifacts.service import SqlArtifactSink
from khoailanggraph.features.runs.models import RunRow
from khoailanggraph.features.runs.recovery import recover_runs
from khoailanggraph.platform.db import make_sync_session_factory
from support.api_runs import API, app, client, open_thread, pending_interrupt, send_task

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
    thread_id = await open_thread(client)

    def crash(sink: Any, *_args: Any, **_kwargs: Any) -> None:
        # The process dies after the walk committed the first writes and before the step ends.
        sink.session.commit()
        raise _Crash

    crashed = False
    with patch.object(nodes, "_supersede_each", crash):
        try:
            await send_task(client, thread_id, [])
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
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, []))["run"]
    assert run["status"] == "succeeded"

    with make_sync_session_factory(app.state.sync_engine)() as session:
        links = session.scalars(
            select(TraceLinkRow).where(TraceLinkRow.created_by_run_id.is_not(None))
        ).all()
    assert links
    assert [link.id for link in links if link.created_by_step_id is None] == []


async def test_the_same_words_written_again_are_no_new_version(
    client: AsyncClient, app: FastAPI
) -> None:
    """An agent that writes an item again with the words it already holds changes nothing: no new
    version of the item or of its document, so what a review approved stays approved."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, []))["run"]
    assert run["status"] == "succeeded"
    engine = app.state.sync_engine

    with make_sync_session_factory(engine)() as session:
        item = session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.kind == "spec_requirement", ArtifactItemRow.deleted_at.is_(None)
            )
        ).first()
        assert item is not None
        artifact = session.get(ArtifactRow, item.artifact_id)
        assert artifact is not None
        before = (item.version, artifact.version)
        sink = SqlArtifactSink(engine)
        sink.bind(session)

        ref = sink.update_item_content(
            str(item.id),
            json.loads(item.content_json or b"{}"),
            reason="rework",
            by_user=False,
            expected_version=item.version,
        )

        session.refresh(item)
        session.refresh(artifact)
        assert (item.version, artifact.version) == before
        assert ref["version"] == before[0]


async def test_a_key_sent_again_with_another_body_is_refused(client: AsyncClient) -> None:
    """A key reused with another body replayed the first response, so the second answer was
    neither applied nor refused."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await pending_interrupt(client, run["id"])
    headers = {"Idempotency-Key": "reused"}
    path = f"{API}/runs/{run['id']}/resume"
    approve = {"interrupt_id": interrupt["id"], "option": "approve"}

    first = await client.post(path, json=approve, headers=headers)
    again = await client.post(path, json=approve, headers=headers)
    changed = await client.post(
        path,
        json={"interrupt_id": interrupt["id"], "option": "other", "feedback": "Something else."},
        headers=headers,
    )

    assert first.status_code == again.status_code == 202
    assert again.json() == first.json()
    assert changed.status_code == 422
    assert changed.json()["code"] == "idempotency_conflict"


async def test_a_key_older_than_its_lifetime_starts_the_work_again(
    app: FastAPI, client: AsyncClient
) -> None:
    headers = {"Idempotency-Key": "old"}
    await open_thread(client)  # signs in
    body = {"name": "Library"}
    first = await client.post(f"{API}/projects", json=body, headers=headers)
    repeated = await client.post(f"{API}/projects", json=body, headers=headers)

    http = app.state.settings.http.model_copy(
        update={"idempotency_key_lifetime": timedelta(microseconds=1)}
    )
    app.state.settings = app.state.settings.model_copy(update={"http": http})
    late = await client.post(f"{API}/projects", json=body, headers=headers)

    assert repeated.json()["id"] == first.json()["id"]
    assert late.status_code == 201
    assert late.json()["id"] != first.json()["id"]
