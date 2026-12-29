"""The machinery a run relies on, proven over HTTP and the store: repeated requests, restarts and
the links that agents write."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from sqlalchemy import delete, select, update

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
from khoailanggraph.modules.artifacts.domain.errors import StaleItemError
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ItemRevisionRow,
)
from khoailanggraph.modules.execution.infrastructure.job_kinds import RUN_JOB
from khoailanggraph.modules.execution.infrastructure.recording.change_sets import run_unit_of_work
from khoailanggraph.modules.execution.infrastructure.recording.journal import SqlRunJournal
from khoailanggraph.modules.execution.infrastructure.run_recovery import recover_runs
from khoailanggraph.modules.execution.infrastructure.walk.run_jobs import RunJobHandler
from khoailanggraph.modules.runs.infrastructure.tables import RunEventRow, RunRow, RunStepRow
from khoailanggraph.modules.trace_links.infrastructure.tables import TraceLinkRow
from khoailanggraph.modules.workflow.requirements_graph.nodes import analyst_loop
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.jobs import SqlJobQueue
from khoailanggraph.shared.jobs.models import JobRow
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType
from support import fake_data
from support.api_runs import app, client, open_thread, pending_interrupt, send_task
from support.fake_llm import DemoCalls

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.aggregate_ids import ItemId

# The change reason that these changes are written with.
REWORK = ChangeReason.REWORK

__all__ = ["app", "client"]


class _Crash(BaseException):
    """The process dying in the middle of a step: nothing of the walk catches it."""


def _items(session: Session, kind: str) -> list[ArtifactItemRow]:
    """The rows of the items of a kind, the deleted ones included."""
    of_kind = select(ArtifactItemRow).where(ArtifactItemRow.kind == kind)
    return list(session.scalars(of_kind.order_by(ArtifactItemRow.key)))


def _raw_requirements(session: Session) -> list[ArtifactItemRow]:
    return _items(session, "raw_requirement")


async def test_a_step_that_fails_midway_leaves_none_of_its_writes(
    client: AsyncClient, app: FastAPI
) -> None:
    """The analyst fails after it wrote its raw requirements: the project has none of them, and
    the client is told of none."""
    thread_id = await open_thread(client)

    with patch.object(analyst_loop, "set_summary", side_effect=RuntimeError("no more")):
        run = (await send_task(client, thread_id, []))["run"]

    assert run["status"] == "failed"
    with make_sync_session_factory(container_of(app).sync_engine())() as session:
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
    analyst still leaves no raw requirement; another process walks the run on once the lease of
    its job has run out."""
    thread_id = await open_thread(client)

    def crash(step: Any, *_args: Any, **_kwargs: Any) -> None:
        # The process dies after a commit of the walk and before the step ends. The notes of the
        # step go to the walk.
        step._stream.__self__.commit()  # noqa: SLF001 - the walk of the step
        raise _Crash

    crashed = False
    # One script of the model for the walk that dies and the one that walks on, as one model.
    script = DemoCalls()
    with (
        patch.object(analyst_loop, "set_summary", crash),
        patch.object(fake_data, "DemoCalls", lambda: script),
    ):
        try:
            await send_task(client, thread_id, [])
        except BaseException as exc:  # noqa: BLE001 - the crash is the point of the test
            crashed = "_Crash" in repr(exc) or isinstance(exc, _Crash)
    assert crashed
    engine = container_of(app).sync_engine()
    with make_sync_session_factory(engine)() as session:
        run = session.scalars(select(RunRow)).one()
        assert run.status == "running"
        assert _raw_requirements(session) == []

    # Another process that starts leaves the run to its job, which the dead process still owns.
    recover_runs(engine)
    with make_sync_session_factory(engine)() as session:
        assert session.scalars(select(RunRow)).one().status == "running"

    # Once the lease of the dead process has run out, another process takes the job over and
    # walks on from the lost step.
    with make_sync_session_factory(engine).begin() as session:
        session.execute(update(JobRow).values(lease_expires_at=datetime(2000, 1, 1)))  # noqa: DTZ001 - the column is naive UTC
    claim = SqlJobQueue(engine).claim([RUN_JOB], "another process", timedelta(minutes=1))
    assert claim is not None
    with patch.object(fake_data, "DemoCalls", lambda: script):
        RunJobHandler(engine, container_of(app).run_job_dependencies()).run(claim)

    with make_sync_session_factory(engine)() as session:
        run = session.scalars(select(RunRow)).one()
        steps = session.scalars(select(RunStepRow).where(RunStepRow.run_id == run.id)).all()
        assert run.status != "running"
        assert run.error_code != "server_restarted"
        assert any(step.node == "analyst" and step.status == "succeeded" for step in steps)
        assert _raw_requirements(session) != []


async def test_a_run_without_a_job_that_was_running_at_a_restart_fails(
    client: AsyncClient, app: FastAPI
) -> None:
    """A run that no job owns, such as one left by an older version, fails when the app starts."""
    thread_id = await open_thread(client)

    def crash(step: Any, *_args: Any, **_kwargs: Any) -> None:
        step._stream.__self__.commit()  # noqa: SLF001 - the walk of the step
        raise _Crash

    with patch.object(analyst_loop, "set_summary", crash):
        try:
            await send_task(client, thread_id, [])
        except BaseException as exc:  # noqa: BLE001 - the crash is the point of the test
            assert "_Crash" in repr(exc) or isinstance(exc, _Crash)  # noqa: PT017 - it may come in a group
    engine = container_of(app).sync_engine()
    with make_sync_session_factory(engine).begin() as session:
        session.execute(delete(JobRow))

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

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
        item = _items(session, "assumption")[0]
        words = item.content_json
        changes = run_unit_of_work(session).change_set()
        changes.change_item(
            item.id,
            {"validation_status": "confirmed"},
            reason=REWORK,
            expected_version=item.version,
        )
        item.version += 1

        with pytest.raises(StaleItemError):
            run_unit_of_work(session).save(changes, SqlRunJournal(session))

        assert item.content_json == words


async def test_a_change_set_saves_several_changes_of_one_item_read_at_one_version(
    client: AsyncClient, app: FastAPI
) -> None:
    """The first change gives the item its next version; the next one was read before it."""
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
        item = _items(session, "assumption")[0]
        read = item.version
        changes = run_unit_of_work(session).change_set()
        changes.change_item(
            item.id,
            {"validation_status": "confirmed"},
            reason=REWORK,
            expected_version=read,
        )
        content = {**json.loads(item.content_json or b"{}"), "title": "Other words"}
        changes.rewrite_item(item.id, content, reason=REWORK, expected_version=read)

        run_unit_of_work(session).save(changes, SqlRunJournal(session))

        session.refresh(item)
        assert item.review_status == ReviewStatus.SUPERSEDED


async def test_a_saved_change_reads_as_it_did_before_the_save(
    client: AsyncClient, app: FastAPI
) -> None:
    """The nodes keep the versions that the change set gave: they are the ones of the store."""
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
        first, second, third = _raw_requirements(session)[:3]
        assumption = _items(session, "assumption")[0]
        analysis_id = first.artifact_id
        changes = run_unit_of_work(session).change_set()
        content = {**read_object(first.content_json), "title": "One more"}
        section = changes.add_item(
            analysis_id,
            ItemKind("section"),
            {"title": "Part", "introduction": None},
        )
        added = changes.add_item(analysis_id, ItemKind("raw_requirement"), content, section.id)
        rewritten = changes.rewrite_item(first.id, {**content, "title": "Shorter"}, reason=REWORK)
        changes.add_link(LinkEntry(LinkType("supersedes"), added.id, first.id))
        changes.add_link(LinkEntry(LinkType("supersedes"), added.id, second.id))
        changes.delete_item(third.id)
        changes.change_item(assumption.id, {"validation_status": "confirmed"}, reason=REWORK)
        changes.move_item(assumption.id, section.id, 1, reason=REWORK)
        changes.move_item(section.id, None, 1, reason=REWORK)
        changes.summarize_artifact(analysis_id, "Another summary.")
        changes.approve_artifact(analysis_id)
        written = (added.id, rewritten.id)
        staged = (
            changes.entries.artifact(analysis_id),
            changes.entries.items_of(analysis_id),
            [set(changes.entries.links_from(item_id)) for item_id in written],
        )

        run_unit_of_work(session).save(changes, SqlRunJournal(session))

        saved = run_unit_of_work(session).change_set().entries
        assert staged == (
            saved.artifact(analysis_id),
            saved.items_of(analysis_id),
            [set(saved.links_from(item_id)) for item_id in written],
        )
        assert _deletion_of(session, third.id) == (True, ChangeReason.DELETED)


def _deletion_of(session: Session, item_id: ItemId) -> tuple[bool, ChangeReason | None]:
    """Whether the item is deleted, and the reason of its last version."""
    row = session.get_one(ArtifactItemRow, item_id, populate_existing=True)
    last_reason = session.scalars(
        select(ItemRevisionRow.change_reason)
        .where(ItemRevisionRow.item_id == item_id)
        .order_by(ItemRevisionRow.version.desc())
    ).first()
    return row.deleted_at is not None, last_reason


async def test_a_link_stays_up_to_date_while_the_words_of_its_target_do(
    client: AsyncClient, app: FastAPI
) -> None:
    """A move, an approval and a status give an item a new version and leave its words alone."""
    thread_id = await open_thread(client)
    await send_task(client, thread_id, [])

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
        target, source = _items(session, "assumption")[0], _raw_requirements(session)[0]
        link = TraceLinkRow(
            id=new_id(),
            project_id=target.project_id,
            link_type="derived_from",
            source_item_id=source.id,
            target_item_id=target.id,
            target_version=target.version,
        )
        session.add(link)
        before = target.version
        changes = run_unit_of_work(session).change_set()
        changes.change_item(target.id, {"validation_status": "confirmed"}, reason=REWORK)
        changes.move_item(target.id, None, 1, reason=REWORK)

        run_unit_of_work(session).save(changes, SqlRunJournal(session))

        session.refresh(link)
        assert target.version == before + 2
        assert link.target_version == target.version


async def test_every_link_an_agent_writes_names_its_step(client: AsyncClient, app: FastAPI) -> None:
    """A retry and a restart take away the links of the steps they undo by the step that wrote
    them, so a link of an agent without its step would outlive the items it joins."""
    thread_id = await open_thread(client)
    run = (await send_task(client, thread_id, []))["run"]
    assert run["status"] == "succeeded"

    with make_sync_session_factory(container_of(app).sync_engine())() as session:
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
    engine = container_of(app).sync_engine()

    with make_sync_session_factory(engine)() as session:
        item = session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.kind == "spec_requirement", ArtifactItemRow.deleted_at.is_(None)
            )
        ).first()
        assert item is not None
        changes = run_unit_of_work(session).change_set()

        unchanged = changes.change_item(
            item.id,
            json.loads(item.content_json or b"{}"),
            reason=REWORK,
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
    path = f"/runs/{run['id']}/resume"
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
    first = await client.post("/projects", json=body, headers=headers)
    repeated = await client.post("/projects", json=body, headers=headers)

    http = (
        container_of(app)
        .settings()
        .http.model_copy(update={"idempotency_key_lifetime": timedelta(microseconds=1)})
    )
    container_of(app).settings.override(
        container_of(app).settings().model_copy(update={"http": http})
    )
    late = await client.post("/projects", json=body, headers=headers)

    assert repeated.json()["id"] == first.json()["id"]
    assert late.status_code == 201
    assert late.json()["id"] != first.json()["id"]
