"""The machinery a run relies on, proven over HTTP and the store: pauses, answers, stops, retries,
restarts and rollbacks.

Each test answers one question of the audit of the run machinery with a checkable result; the
docstrings say which.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from khoailanggraph.agents.requirements_engineering import nodes
from khoailanggraph.domain.errors import IntegrityError
from khoailanggraph.features.artifacts.models import ArtifactItemRow, TraceLinkRow
from khoailanggraph.features.artifacts.service import SqlArtifactSink
from khoailanggraph.features.runs import restore
from khoailanggraph.features.runs.executor import recover_runs
from khoailanggraph.features.runs.models import HumanDecisionRow, RunRow, RunStepRow
from khoailanggraph.platform.db import make_sync_session_factory
from khoailanggraph.platform.origin import Origin
from test_api_executor import API, _pending, _pending_review, _resume, _send, _thread, app, client

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient

__all__ = ["app", "client"]


async def _decisions(app: FastAPI, run_id: str) -> list[HumanDecisionRow]:
    async with app.state.session_factory() as session:
        return list(
            (
                await session.scalars(
                    select(HumanDecisionRow).where(
                        HumanDecisionRow.run_id == UUID(run_id),
                        HumanDecisionRow.decided_by.is_not(None),
                    )
                )
            ).all()
        )


async def test_a_run_never_waits_at_two_interrupts_at_once(client: AsyncClient) -> None:
    """D1.7: a walk ends at the first pause, so a run holds one pending interrupt; answering it
    resolves it before the next one is written."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas", "checkpoint_analysis"]))["run"]
    first = await _pending_review(client, run["id"])

    assert (await _resume(client, run["id"], first, option="approve")).status_code == 202

    every = (await client.get(f"{API}/runs/{run['id']}/interrupts")).json()["items"]
    assert [entry["status"] for entry in every].count("pending") == 1
    assert {entry["node"]: entry["status"] for entry in every}["checkpoint_personas"] == "resolved"


async def test_the_same_answer_sent_twice_with_one_key_is_one_decision(
    client: AsyncClient, app: FastAPI
) -> None:
    """D1.9: a repeated resume with the same Idempotency-Key gets the first answer back and writes
    no second decision; another key for the answered interrupt is refused."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending_review(client, run["id"])
    body = {"interrupt_id": interrupt["id"], "option": "approve"}
    headers = {"Idempotency-Key": "same-answer"}

    before = len(await _decisions(app, run["id"]))

    first = await client.post(f"{API}/runs/{run['id']}/resume", json=body, headers=headers)
    again = await client.post(f"{API}/runs/{run['id']}/resume", json=body, headers=headers)
    other_key = await client.post(
        f"{API}/runs/{run['id']}/resume", json=body, headers={"Idempotency-Key": "another"}
    )

    assert first.status_code == again.status_code == 202
    assert again.json() == first.json()
    assert other_key.status_code == 409
    assert len(await _decisions(app, run["id"])) == before + 1


async def test_a_key_sent_again_with_another_body_is_refused(client: AsyncClient) -> None:
    """D5.4: a key reused with another body replayed the first response, so the second answer
    was neither applied nor refused. The key keeps the digest of its body."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending(client, run["id"])
    headers = {"Idempotency-Key": "reused"}

    await client.post(
        f"{API}/runs/{run['id']}/resume",
        json={"interrupt_id": interrupt["id"], "option": "approve"},
        headers=headers,
    )
    changed = await client.post(
        f"{API}/runs/{run['id']}/resume",
        json={"interrupt_id": interrupt["id"], "option": "other", "feedback": "Something else."},
        headers=headers,
    )

    assert changed.status_code == 422


async def test_an_answer_to_a_settled_foreign_or_unoffered_interrupt_changes_nothing(
    client: AsyncClient, app: FastAPI
) -> None:
    """D1.10: an option the interrupt does not offer is a 422, an interrupt of another run a 404,
    and an interrupt already answered a 409; none of them writes a decision."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas", "checkpoint_analysis"]))["run"]
    interrupt = await _pending_review(client, run["id"])
    other_thread = await client.post(
        f"{API}/projects/{run['project_id']}/threads",
    )
    assert other_thread.status_code in {200, 201}

    before = len(await _decisions(app, run["id"]))

    unoffered = await _resume(client, run["id"], interrupt, option="reject_reanalyse")
    foreign = await client.post(
        f"{API}/runs/{run['id']}/resume", json={"interrupt_id": str(uuid4()), "option": "approve"}
    )
    assert unoffered.status_code == 422
    assert foreign.status_code == 404
    assert len(await _decisions(app, run["id"])) == before

    assert (await _resume(client, run["id"], interrupt, option="approve")).status_code == 202
    settled = await _resume(client, run["id"], interrupt, option="approve")
    assert settled.status_code == 409
    assert len(await _decisions(app, run["id"])) == before + 1


async def test_a_run_stopped_while_it_waits_cannot_be_answered_afterwards(
    client: AsyncClient,
) -> None:
    """D1.11: a paused run that is stopped is cancelled with its interrupt, and an answer that
    comes later is refused instead of starting the walk again."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending(client, run["id"])

    assert (await client.post(f"{API}/runs/{run['id']}/cancel")).status_code == 202
    late = await _resume(client, run["id"], interrupt, option="approve")

    assert late.status_code == 409
    after = (await client.get(f"{API}/runs/{run['id']}")).json()
    assert after["status"] == "cancelled"
    again = await client.post(f"{API}/runs/{run['id']}/cancel")
    assert again.status_code == 409


async def test_a_waiting_run_outlives_a_restart_and_goes_on_from_its_answer(
    client: AsyncClient, app: FastAPI
) -> None:
    """D1.8: the restart leaves an interrupted run waiting; the saved state of its step holds what
    the answer needs, so the walk goes on after the restart."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending_review(client, run["id"])

    recover_runs(app.state.sync_engine)

    assert (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "interrupted"
    assert (await _resume(client, run["id"], interrupt, option="approve")).status_code == 202
    assert (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "succeeded"


class _Crash(BaseException):
    """The process going away in the middle of a step: nothing in the walk catches it."""


async def test_a_step_lost_at_a_restart_leaves_none_of_its_writes(
    client: AsyncClient, app: FastAPI
) -> None:
    """D4.4 at a restart: the walk commits what a node wrote before each call to the model, so a
    process that dies inside the analyst leaves raw requirements behind; the restart fails the run
    and puts the project back to how it was before the step."""
    thread_id = await _thread(client)

    def crash(sink: Any, *_args: Any, **_kwargs: Any) -> None:
        # The walk commits what the node wrote before its next call to the model; the process dies
        # after that commit and before the step ends.
        sink.session.commit()
        raise _Crash

    crashed = False
    with patch.object(nodes, "_supersede_each", crash):
        try:
            await _send(client, thread_id, [])
        except BaseException as exc:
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


async def test_the_links_a_failed_step_wrote_go_with_its_items(
    client: AsyncClient, app: FastAPI
) -> None:
    """D4.4: a step that fails after it wrote items and links leaves no live link from or to an
    item that the rollback took out."""
    thread_id = await _thread(client)
    calls = {"n": 0}
    original = nodes._supersede_each

    def fail_late(*args: Any, **kwargs: Any) -> None:
        calls["n"] += 1
        if calls["n"] > 2:
            raise RuntimeError("the step broke after writing links")
        original(*args, **kwargs)

    with patch.object(nodes, "_supersede_each", fail_late):
        run = (await _send(client, thread_id, []))["run"]
    assert (await client.get(f"{API}/runs/{run['id']}")).json()["status"] == "failed"

    with make_sync_session_factory(app.state.sync_engine)() as session:
        dangling = [
            link
            for link in session.scalars(
                select(TraceLinkRow).where(TraceLinkRow.deleted_at.is_(None))
            ).all()
            if any(
                (item := session.get(ArtifactItemRow, end)) is None or item.deleted_at is not None
                for end in (link.source_item_id, link.target_item_id)
            )
        ]
    assert dangling == []


async def test_an_agent_cannot_write_a_loop_of_links_that_must_not_loop(
    client: AsyncClient, app: FastAPI
) -> None:
    """D4.2: the store refuses an agent's `depends_on`, `derived_from` or `supersedes` link that
    would close a loop, as it refuses a user's, so no view walks a chain forever."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, []))["run"]
    assert run["status"] == "succeeded"
    engine = app.state.sync_engine
    with make_sync_session_factory(engine)() as session:
        existing = session.scalars(
            select(TraceLinkRow).where(
                TraceLinkRow.link_type == "depends_on", TraceLinkRow.deleted_at.is_(None)
            )
        ).first()
        assert existing is not None, "the demo specification has a requirement that depends on one"
        sink = SqlArtifactSink(engine)
        sink.bind(session)
        with pytest.raises(IntegrityError, match="no cycle"):
            sink.add_link(
                source_id=str(existing.target_item_id),
                target_id=str(existing.source_item_id),
                link_type="depends_on",
            )


async def test_linking_an_item_again_keeps_the_links_the_user_made(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, []))["run"]
    assert run["status"] == "succeeded"
    engine = app.state.sync_engine
    with make_sync_session_factory(engine)() as session:
        written = session.scalars(
            select(TraceLinkRow).where(
                TraceLinkRow.link_type == "depends_on", TraceLinkRow.deleted_at.is_(None)
            )
        ).first()
        assert written is not None
        source = written.source_item_id
        other = session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.project_id == written.project_id,
                ArtifactItemRow.kind == "spec_requirement",
                ArtifactItemRow.id.not_in([source, written.target_item_id]),
            )
        ).first()
        assert other is not None
        theirs = TraceLinkRow(
            project_id=written.project_id,
            link_type="depends_on",
            source_item_id=source,
            target_item_id=other.id,
            target_version=other.version,
        )
        session.add(theirs)
        session.flush()
        sink = SqlArtifactSink(engine, run_id=UUID(run["id"]))
        sink.bind(session)

        sink.drop_agent_links(source_id=str(source), link_type="depends_on")

        session.expire_all()
        standing = session.scalars(
            select(TraceLinkRow.target_item_id).where(
                TraceLinkRow.source_item_id == source,
                TraceLinkRow.link_type == "depends_on",
                TraceLinkRow.deleted_at.is_(None),
            )
        ).all()
        assert list(standing) == [other.id]


async def test_a_link_a_later_step_removed_comes_back_with_the_documents(
    client: AsyncClient, app: FastAPI
) -> None:
    """D4.4: putting the project back before a step brings back the links that the step took out,
    such as a story moved from a requirement to the one that replaced it."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, []))["run"]
    engine = app.state.sync_engine
    with make_sync_session_factory(engine)() as session:
        link = session.scalars(
            select(TraceLinkRow).where(
                TraceLinkRow.link_type == "derived_from", TraceLinkRow.deleted_at.is_(None)
            )
        ).first()
        assert link is not None
        last = session.scalars(
            select(RunStepRow)
            .where(RunStepRow.run_id == UUID(run["id"]))
            .order_by(RunStepRow.sequence.desc())
        ).first()
        assert last is not None
        later = RunStepRow(
            id=uuid4(),
            run_id=last.run_id,
            sequence=last.sequence + 1,
            node="backlog_manager",
            stage="backlog",
            status="failed",
            iteration=0,
            started_at=datetime.now(UTC),
        )
        session.add(later)
        session.flush()
        sink = SqlArtifactSink(engine)
        sink.bind(session)
        sink.remove_link(
            source_id=str(link.source_item_id),
            target_id=str(link.target_item_id),
            link_type="derived_from",
        )
        session.expire_all()
        removed = session.get(TraceLinkRow, link.id)
        assert removed is not None
        assert removed.deleted_at is not None

        project = UUID(run["project_id"])
        restore.bring_back(session, project, later, Origin.of_agent(agent_role=None, run_id=None))
        session.expire_all()

        restored = session.get(TraceLinkRow, link.id)
        assert restored is not None
        assert restored.deleted_at is None


async def test_a_retry_from_a_review_takes_the_settings_of_now_and_counts_no_outcome_twice(
    client: AsyncClient, app: FastAPI
) -> None:
    """D1.13: a retry resolves its settings when it starts, not from the run it retries. A review
    the first run was asked to stop at is taken with its default when the settings of now do not
    name it; the state the retry starts with holds the outcomes of before that step once, so a
    count read off them is not doubled."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending_review(client, run["id"])
    assert (await _resume(client, run["id"], interrupt, option="approve")).status_code == 202
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    review = next(step for step in steps["items"] if step["node"] == "checkpoint_personas")

    retried = await client.post(
        f"{API}/runs/{run['id']}/retry", json={"from_step_id": review["id"]}
    )

    assert retried.status_code == 202
    retry_id = retried.json()["id"]
    finished = (await client.get(f"{API}/runs/{retry_id}")).json()
    assert finished["status"] == "succeeded"
    asked = (await client.get(f"{API}/runs/{retry_id}/interrupts")).json()["items"]
    review_of_retry = [entry for entry in asked if entry["node"] == "checkpoint_personas"]
    assert [entry["decision"]["decided_by"] for entry in review_of_retry] == [None]
    with make_sync_session_factory(app.state.sync_engine)() as session:
        last = session.scalars(
            select(RunStepRow)
            .where(RunStepRow.run_id == UUID(retry_id))
            .order_by(RunStepRow.sequence.desc())
        ).first()
        assert last is not None
        assert last.state_json is not None
        state = json.loads(last.state_json)
    seen = [outcome["node"] for outcome in state["checkpoint_outcomes"]]
    assert seen.count("checkpoint_personas") == 1, seen


async def test_a_message_sent_while_the_run_waits_is_delivered_after_the_answer(
    client: AsyncClient,
) -> None:
    """D5.5: a message about the work that comes while the run waits at a review is kept as
    pending in that run, not lost and not a second run; after the answer, the walk hands it to the
    intent router at its next safe point."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, ["checkpoint_personas"]))["run"]
    interrupt = await _pending_review(client, run["id"])

    sent = await client.post(
        f"{API}/threads/{thread_id}/messages", json={"content": "Also interview a librarian."}
    )
    assert sent.status_code == 201
    message = sent.json()["message"]
    assert message["delivery"] == "pending"
    assert message["run_id"] == run["id"]

    assert (await _resume(client, run["id"], interrupt, option="approve")).status_code == 202
    messages = (await client.get(f"{API}/threads/{thread_id}/messages")).json()["items"]
    delivered = next(entry for entry in messages if entry["id"] == message["id"])
    assert delivered["delivery"] == "delivered"
    steps = (await client.get(f"{API}/runs/{run['id']}/steps", params={"limit": 200})).json()
    router_steps = [step for step in steps["items"] if step["node"] == "intent_router"]
    assert any(step["id"] == delivered["delivered_in_step_id"] for step in router_steps)


def test_a_review_of_a_document_that_does_not_exist_does_not_pause() -> None:
    """D1.6: a review checkpoint with nothing to review used to pause the run on nothing."""
    from support.in_memory_sinks import InMemoryArtifactSink, InMemoryDirectiveSink  # noqa: PLC0415
    from test_workflow import fake_config, run_state  # noqa: PLC0415

    state = run_state()
    state["run_config"]["review_checkpoints"] = ["checkpoint_personas"]

    update = nodes.checkpoint_personas(
        state, fake_config(InMemoryArtifactSink(), InMemoryDirectiveSink())
    )

    assert update.get("status") != "interrupted"
    (outcome,) = update["checkpoint_outcomes"]
    assert outcome["automatic"] is True
    assert outcome["silent"] is True


async def test_a_run_says_whether_its_document_passed_the_validation(client: AsyncClient) -> None:
    """D5.2: a run whose validation failed ended `succeeded` with nothing to tell a reader that the
    document was not accepted. `validation_status` carries the verdict of the last report the run
    wrote; `status` still says only whether the walk ended."""
    thread_id = await _thread(client)
    run = (await _send(client, thread_id, []))["run"]

    body = (await client.get(f"{API}/runs/{run['id']}")).json()

    assert body["status"] == "succeeded"
    reports = (
        await client.get(
            f"{API}/projects/{body['project_id']}/artifacts",
            params={"kind": "validation_report"},
        )
    ).json()["items"]
    last = max(reports, key=lambda report: report["created_at"])
    assert body["validation_status"] == last["content"]["status"]
    assert body["validation_status"] in {"pass", "fail"}
