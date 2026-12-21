"""The machinery a run relies on, proven over HTTP and the store: repeated requests, restarts and
the links that agents write."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.domain.entries import ItemKind, LinkEntry, LinkType
from khoailanggraph.domain.errors import StaleItemError
from khoailanggraph.features.artifacts import RunJournal, change_set_of, save_changes
from khoailanggraph.features.artifacts.models import ArtifactItemRow, TraceLinkRow
from khoailanggraph.features.runs.models import RunEventRow, RunRow, RunStepRow
from khoailanggraph.features.runs.recovery import recover_runs
from khoailanggraph.platform.db import make_sync_session_factory
from khoailanggraph.platform.json_bytes import read_object
from support.api_runs import API, app, client, open_thread, pending_interrupt, send_task

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient
    from sqlalchemy.orm import Session

__all__ = ["app", "client"]


class _Crash(BaseException):
    """The process dying in the middle of a step: nothing of the walk catches it."""


def _raw_requirements(session: Session) -> list[ArtifactItemRow]:
    """The rows of the raw requirements, the deleted ones included."""
    kind = ArtifactItemRow.kind == "raw_requirement"
    return list(session.scalars(select(ArtifactItemRow).where(kind)))


async def test_a_step_that_fails_midway_leaves_none_of_its_writes(
    client: AsyncClient, app: FastAPI
) -> None:
    """The analyst fails after it wrote its raw requirements: the project has none of them, and
    the client is told of none."""
    thread_id = await open_thread(client)

    with patch.object(nodes, "_supersede_each", side_effect=RuntimeError("no more")):
        run = (await send_task(client, thread_id, []))["run"]

    assert run["status"] == "failed"
    with make_sync_session_factory(app.state.sync_engine)() as session:
        failed = session.scalars(select(RunStepRow).order_by(RunStepRow.sequence.desc())).first()
        assert failed is not None
        assert (failed.node, failed.status) == ("analyst", "failed")
        events = session.scalars(select(RunEventRow).where(RunEventRow.step_id == failed.id))
        assert {event.type for event in events}.isdisjoint({"artifact_created", "artifact_delta"})
        assert _raw_requirements(session) == []


async def test_a_step_lost_at_a_restart_leaves_none_of_its_writes(
    client: AsyncClient, app: FastAPI
) -> None:
    """The walk commits the text of the model while a step runs. A process that dies inside the
    analyst still leaves no raw requirement, and the restart fails the run."""
    thread_id = await open_thread(client)

    def crash(sink: Any, *_args: Any, **_kwargs: Any) -> None:
        # The process dies after a commit of the walk and before the step ends.
        sink._journal.session.commit()  # noqa: SLF001 - the session of the walk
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
        assert _raw_requirements(session) == []

    recover_runs(engine)

    with make_sync_session_factory(engine)() as session:
        run = session.scalars(select(RunRow)).one()
        assert run.status == "failed"
        assert run.error_code == "server_restarted"
        assert _raw_requirements(session) == []


async def test_an_item_that_changed_before_the_save_is_not_overwritten(
    client: AsyncClient, app: FastAPI
) -> None:
    """A change is checked again when it is saved: the item may have a newer version by then."""
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])

    with make_sync_session_factory(app.state.sync_engine)() as session:
        item = _raw_requirements(session)[0]
        words = item.content_json
        changes = change_set_of(session)
        changes.change_item(
            str(item.id),
            {"title": "Of the step"},
            reason="rework",
            by_user=False,
            expected_version=item.version,
        )
        item.version += 1

        with pytest.raises(StaleItemError):
            save_changes(changes, RunJournal(session))

        assert item.content_json == words


async def test_a_saved_change_reads_as_it_did_before_the_save(
    client: AsyncClient, app: FastAPI
) -> None:
    """The nodes keep the versions that the change set gave: they are the ones of the store."""
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])

    with make_sync_session_factory(app.state.sync_engine)() as session:
        first, second = _raw_requirements(session)[:2]
        analysis_id = str(first.artifact_id)
        changes = change_set_of(session)
        content = {**read_object(first.content_json), "title": "One more"}
        added = changes.add_item(analysis_id, ItemKind("raw_requirement"), content)
        changes.change_item(added.id, {"title": "Shorter"}, reason="rework", by_user=False)
        changes.add_link(LinkEntry(LinkType("supersedes"), added.id, str(second.id)))
        changes.supersede_item(str(second.id))
        changes.summarize_artifact(analysis_id, "Another summary.")
        changes.approve_artifact(analysis_id)
        staged = (
            changes.entries.artifact(analysis_id),
            changes.entries.items_of(analysis_id),
            changes.entries.links_from(added.id),
        )

        save_changes(changes, RunJournal(session))

        saved = change_set_of(session).entries
        assert staged == (
            saved.artifact(analysis_id),
            saved.items_of(analysis_id),
            saved.links_from(added.id),
        )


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
        changes = change_set_of(session)

        unchanged = changes.change_item(
            str(item.id),
            json.loads(item.content_json or b"{}"),
            reason="rework",
            by_user=False,
            expected_version=item.version,
        )

        assert changes.changes == ()
        assert unchanged.version == item.version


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
