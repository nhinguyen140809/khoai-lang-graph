"""Messages answered by a worker: one that stops in the middle of an answer leaves the user with one
answer, or one run of the work, and with the whole cost."""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.assistant.infrastructure.tables import HandedOnMessageRow
from khoailanggraph.modules.execution.adapters import RUN_JOB
from khoailanggraph.modules.runs.adapters import RunExecutionMode
from khoailanggraph.modules.runs.infrastructure.tables import RunEventRow, RunStepRow
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.modules.usage.infrastructure.tables import CostEntryRow
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.jobs.models import JobRow
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from support.api_runs import open_thread
from support.app import open_app
from support.replies import claim_reply, do_replies, reply_handler
from support.scripted_assistant import OPEN, SEEN, STEPS, assistant_replies
from support.scripted_assistant import send_message as send
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator
    from pathlib import Path

    from fastapi import FastAPI
    from sqlalchemy.orm import Session

NO_LEASE = timedelta(0)
QUESTION = "Which document should I read first?"
ANSWERED: dict[str, Any] = {"kind": "general", "text": "Read the interviews first."}
ABOUT_THE_WORK: dict[str, Any] = {"kind": "workflow"}


class _Stop(BaseException):
    """The process of the worker stops: nothing of the answer catches it."""


@pytest.fixture
async def app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    settings = make_settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'answers.db'}",
        run_execution=RunExecutionMode.WORKER,
    )
    async with open_app(settings) as application:
        yield application


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url=f"http://testserver{V1_PREFIX}",
        headers={"Origin": "http://localhost:3000"},
    ) as http:
        yield http


@pytest.fixture
def session(app: FastAPI) -> Iterator[Session]:
    with make_sync_session_factory(container_of(app).sync_engine())() as opened:
        yield opened


async def _runs(client: AsyncClient, thread_id: str) -> list[dict[str, Any]]:
    """The runs of a thread, oldest first."""
    items = (await client.get(f"/threads/{thread_id}/runs")).json()["items"]
    return sorted(items, key=lambda run: int(run["number"]))


async def _messages(client: AsyncClient, thread_id: str) -> list[dict[str, Any]]:
    return list((await client.get(f"/threads/{thread_id}/messages")).json()["items"])


async def _stop_at_commit(app: FastAPI, number: int) -> bool:
    """Do the next answer in a worker that stops right after a commit; False when it ended first."""
    claim = claim_reply(app, NO_LEASE)
    assert claim is not None
    commit, commits = AsyncSession.commit, 0

    async def stopping(of: AsyncSession) -> None:
        nonlocal commits
        await commit(of)
        commits += 1
        if commits == number:
            raise _Stop

    with patch.object(AsyncSession, "commit", stopping):
        try:
            await asyncio.to_thread(reply_handler(app).run, claim)
        except _Stop:
            return True
    return False


def _script_a_read() -> None:
    STEPS.append({"tool_calls": [{"tool": "run_settings", "key": None}]})


async def test_the_request_leaves_the_reply_to_a_worker(client: AsyncClient, app: FastAPI) -> None:
    thread_id = await open_thread(client)
    with assistant_replies(**ANSWERED):
        sent = (await send(client, thread_id, QUESTION)).json()
        assert sent["run"]["status"] == "running"
        assert SEEN == [], "the process of the API called no model"

        assert await do_replies(app) == 1

    assert (await _runs(client, thread_id))[0]["status"] == "succeeded"
    assert (await _messages(client, thread_id))[-1]["content"] == ANSWERED["text"]


@pytest.mark.parametrize("commit", range(1, 7))
async def test_a_worker_that_stops_at_any_commit_leaves_one_reply_with_its_whole_cost(
    client: AsyncClient, app: FastAPI, session: Session, commit: int
) -> None:
    thread_id = await open_thread(client)
    with assistant_replies(**ANSWERED):
        _script_a_read()
        await send(client, thread_id, QUESTION)
        if not await _stop_at_commit(app, commit):
            pytest.skip("the answer has fewer commits")
        await do_replies(app)
        calls = len(SEEN)

    [run] = await _runs(client, thread_id)
    assert run["status"] == "succeeded"
    authors = [message["author"] for message in await _messages(client, thread_id)]
    assert authors == ["user", "agent"]
    steps = session.scalars(select(RunStepRow).order_by(RunStepRow.sequence)).all()
    assert len(steps) <= 2
    usage = sync_cost_ledger(session).usage_of_sources([step.id for step in steps])
    assert run["usage"]["output_tokens"] == sum(each.output_tokens for each in usage.values())
    each = run["usage"]["output_tokens"] / calls
    assert each > 0, "every call that returned is counted"
    events = session.scalars(select(RunEventRow).order_by(RunEventRow.sequence)).all()
    assert [event.sequence for event in events] == list(range(1, len(events) + 1))
    assert [event.type for event in events].count(RunEventType.DONE) == 1


@pytest.mark.parametrize("commit", range(1, 7))
async def test_a_worker_that_stops_at_any_commit_starts_the_work_once(
    client: AsyncClient, app: FastAPI, session: Session, commit: int
) -> None:
    thread_id = await open_thread(client)
    with assistant_replies(**ABOUT_THE_WORK):
        _script_a_read()
        await send(client, thread_id, "Build a mentoring platform.")
        if not await _stop_at_commit(app, commit):
            pytest.skip("the answer has fewer commits")
        await do_replies(app)

    [run] = await _runs(client, thread_id)
    assert (run["status"], run["workflow_name"] != "assistance") == ("queued", True)
    [job] = session.scalars(select(JobRow).where(JobRow.kind == RUN_JOB)).all()
    assert json.loads(job.payload_json)["run_id"] == run["id"]
    [handed_on] = session.scalars(select(HandedOnMessageRow)).all()
    assert handed_on.kind == "workflow"
    costs = session.scalars(select(CostEntryRow)).all()
    assert {cost.agent_role for cost in costs} == {"assistant"}
    assert sum(cost.output_tokens for cost in costs) > 0, "deciding stays paid without its run"


async def test_a_message_that_comes_while_the_last_one_goes_to_the_work_gets_a_reply(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await open_thread(client)
    claimed = None
    with assistant_replies(**ABOUT_THE_WORK):
        OPEN.clear()
        try:
            await send(client, thread_id, "Build a mentoring platform.")
            claimed = claim_reply(app)
            assert claimed is not None
            job = asyncio.create_task(asyncio.to_thread(reply_handler(app).run, claimed))
            await asyncio.sleep(0.5)  # the model has its only prompt and is held
            late = (await send(client, thread_id, "Add a mobile app too.")).json()
            assert late["message"]["delivery"] == "pending"
        finally:
            OPEN.set()
        await job
        assert await do_replies(app) == 1, "the late message has an answer of its own"

    sent = [m for m in await _messages(client, thread_id) if m["author"] == "user"]
    [run] = await _runs(client, thread_id)
    assert [message["run_id"] for message in sent] == [run["id"], run["id"]]


@pytest.mark.parametrize("decision", [ABOUT_THE_WORK, ANSWERED])
async def test_a_reply_that_is_cancelled_while_the_assistant_decides_starts_nothing(
    client: AsyncClient, app: FastAPI, decision: dict[str, Any]
) -> None:
    thread_id = await open_thread(client)
    with assistant_replies(**decision):
        OPEN.clear()
        try:
            await send(client, thread_id, "Build a mentoring platform.")
            claimed = claim_reply(app)
            assert claimed is not None
            job = asyncio.create_task(asyncio.to_thread(reply_handler(app).run, claimed))
            await asyncio.sleep(0.5)  # the model has its only prompt and is held
            [run] = await _runs(client, thread_id)
            cancel = await client.post(f"/runs/{run['id']}/cancel")
            assert cancel.status_code == 202, cancel.text
        finally:
            OPEN.set()
        await job

    assert [run["status"] for run in await _runs(client, thread_id)] == ["cancelled"]
    assert [message["author"] for message in await _messages(client, thread_id)] == ["user"]


async def test_a_reply_that_is_given_up_fails_and_the_next_message_gets_one(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await open_thread(client)
    with assistant_replies(**ANSWERED):
        await send(client, thread_id, QUESTION)
        await send(client, thread_id, "And after that one?")
        claim = claim_reply(app)
        assert claim is not None
        await asyncio.to_thread(reply_handler(app).gave_up, claim, "stopped")
        assert await do_replies(app) == 1

    assert [run["status"] for run in await _runs(client, thread_id)] == ["failed", "succeeded"]


async def test_a_worker_that_lost_the_reply_writes_nothing_more(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await open_thread(client)
    with assistant_replies(**ANSWERED):
        await send(client, thread_id, QUESTION)
        former = claim_reply(app, NO_LEASE)
        assert former is not None
        assert claim_reply(app) is not None, "another worker has the answer now"

        with pytest.raises(Exception, match="ended"):
            await asyncio.to_thread(reply_handler(app).run, former)

    assert [run["status"] for run in await _runs(client, thread_id)] == ["running"]
    assert [message["author"] for message in await _messages(client, thread_id)] == ["user"]
