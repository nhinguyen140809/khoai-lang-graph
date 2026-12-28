"""Runs walked by a worker: a worker that stops in the middle of a run loses nothing the user said,
repeats at most one step, and leaves no trace of the lost one in the documents."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from typing import TYPE_CHECKING, Any
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from khoailanggraph.api.versions import V1_PREFIX
from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
    ProjectKeyCounterRow,
)
from khoailanggraph.modules.execution.adapters import RUN_JOB
from khoailanggraph.modules.execution.application.model_calls.call_hooks import RunCallHooks
from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
from khoailanggraph.modules.execution.application.walk.step_execution import StepExecution
from khoailanggraph.modules.execution.infrastructure.recording.step_results import (
    SessionWalkTransaction,
)
from khoailanggraph.modules.execution.infrastructure.walk.run_execution import RunExecution
from khoailanggraph.modules.runs.adapters import RunExecutionMode
from khoailanggraph.modules.runs.infrastructure.tables import (
    DirectiveRow,
    RunEventRow,
    RunRow,
    RunStepRow,
)
from khoailanggraph.modules.threads.infrastructure.messages import message_store
from khoailanggraph.modules.threads.infrastructure.messages.message_store import lock_thread
from khoailanggraph.modules.usage import BudgetPeriod, CostEntry, CostSource, UsageTotals
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.modules.usage.infrastructure.tables import BudgetRow, CostEntryRow
from khoailanggraph.modules.workflow import NodeId, StepStatus
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.jobs import SqlJobQueue
from khoailanggraph.shared.jobs.models import JobRow
from khoailanggraph.shared.kernel.aggregate_ids import RunId, ThreadId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.time.system_clock import utcnow
from support import fake_data
from support.api_runs import open_thread, pending_interrupt, resume_run
from support.api_runs import send_task as send
from support.app import job_handlers_of, open_app
from support.fake_llm import DemoCalls
from support.replies import do_replies
from support.settings import make_settings

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator, Sequence
    from pathlib import Path

    from fastapi import FastAPI
    from sqlalchemy import Select
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.jobs import Claim, JobHandler
    from khoailanggraph.shared.types.model_id import ModelId

LEASE = timedelta(minutes=5)
NO_LEASE = timedelta(0)


class _Stop(BaseException):
    """The process of the worker stops: nothing of the walk catches it."""


@pytest.fixture
async def app(tmp_path: Path) -> AsyncIterator[FastAPI]:
    settings = make_settings(
        database_url=f"sqlite+aiosqlite:///{tmp_path / 'worker.db'}",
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


def _handler(app: FastAPI) -> JobHandler:
    return job_handlers_of(app)[RUN_JOB]


async def _send(
    client: AsyncClient, app: FastAPI, thread_id: str, reviews: list[str] | None = None
) -> dict[str, Any]:
    """Send a message about the work, have the assistant hand it on, and return the run of it."""
    await send(client, thread_id, reviews)
    assert await do_replies(app) == 1
    runs = (await client.get(f"/threads/{thread_id}/runs")).json()["items"]
    return dict(next(run for run in runs if run["workflow_name"] != "assistance"))


def _claim(app: FastAPI, lease: timedelta = LEASE) -> Claim | None:
    return SqlJobQueue(container_of(app).sync_engine()).claim([RUN_JOB], "worker", lease)


def _run_jobs_left(session: Session) -> int:
    """The jobs of runs that wait; a reply also leaves the job of the summary of its thread."""
    return (
        session.scalar(select(func.count()).select_from(JobRow).where(JobRow.kind == RUN_JOB)) or 0
    )


def _work(app: FastAPI) -> int:
    """Do the jobs that wait; returns how many there were."""
    done = 0
    while (claim := _claim(app)) is not None:
        _handler(app).run(claim)
        assert SqlJobQueue(container_of(app).sync_engine()).complete(claim)
        done += 1
    return done


def _work_until_commit(app: FastAPI, number: int, script: DemoCalls) -> bool:
    """Do the next job in a worker that stops right after a commit of the walk; False when the walk
    ended before it. The scripted model is put back to where it was before the lost step: it answers
    by the number of the call and with fixed keys, where a model answers what its prompt says."""
    claim = _claim(app, NO_LEASE)
    assert claim is not None
    commit, commits = RunWalk.commit, 0
    begin = StepExecution.begin  # the moment the keys are noted at
    keys: dict[tuple[UUID, str], int] = {}
    calls: dict[str, int] = {}

    def noting_script(steps: StepExecution, name: str) -> None:
        keys.clear()
        transaction = steps.walk.transaction
        assert isinstance(transaction, SessionWalkTransaction)
        keys.update(_key_counters(transaction.session))
        calls.clear()
        calls.update(script.counts)
        begin(steps, NodeId(name))

    def stopping(walk: RunWalk) -> None:
        nonlocal commits
        commit(walk)
        commits += 1
        if commits == number:
            raise _Stop

    # The lease has run out, which the guard does not look at: only a new claim ends this one.
    with (
        patch.object(RunWalk, "commit", stopping),
        patch.object(StepExecution, "begin", noting_script),
    ):
        try:
            _handler(app).run(claim)
        except _Stop:
            _number_again_from(app, keys)
            script.counts = calls
            # A new worker holds nothing of the turns that the lost one still meant to send.
            script.loop_turns = []
            return True
    return False


def _key_counters(session: Session) -> dict[tuple[UUID, str], int]:
    rows = session.scalars(select(ProjectKeyCounterRow)).all()
    return {(row.project_id, row.prefix): row.last_number for row in rows}


def _number_again_from(app: FastAPI, keys: dict[tuple[UUID, str], int]) -> None:
    """Free the keys of the lost step for the step that is done again; the app never uses a key
    twice."""
    with make_sync_session_factory(container_of(app).sync_engine()).begin() as session:
        for item in session.scalars(select(ArtifactItemRow)).all():
            # `AR-001`, or `IV-001#1` for a line of the interview with that key.
            prefix, _, number = str(item.key).partition("#")[0].rpartition("-")
            if item.kind == "backlog_item":
                prefix = "backlog"  # epics and stories share one count
            if int(number) > keys.get((item.project_id, prefix), 0):
                item.key = f"{item.key}-lost"
        for row in session.scalars(select(ProjectKeyCounterRow)).all():
            row.last_number = keys.get((row.project_id, row.prefix), 0)


def _stop_in(app: FastAPI, node: str | None = None) -> None:
    """Do the next job in a worker that stops after a step of the node, or the first step, began."""
    claim = _claim(app, NO_LEASE)
    assert claim is not None
    begin = StepExecution.begin  # the moment a worker is stopped at

    def stopping(steps: StepExecution, name: str) -> None:
        begin(steps, NodeId(name))
        if node in {name, None}:
            raise _Stop

    with patch.object(StepExecution, "begin", stopping), pytest.raises(_Stop):
        _handler(app).run(claim)


def _steps(session: Session, run_id: str) -> list[tuple[str, str]]:
    session.expire_all()
    return [
        (step.node, step.status)
        for step in session.scalars(
            select(RunStepRow).join(RunRow).order_by(RunRow.number, RunStepRow.sequence)
        )
        if str(step.run_id) == run_id
    ]


def _output_tokens_of_steps(session: Session, steps: Sequence[RunStepRow]) -> list[int]:
    """What each step cost in output tokens, as the ledger of the costs keeps it."""
    usage = sync_cost_ledger(session).usage_of_sources([step.id for step in steps])
    return [usage.get(step.id, UsageTotals()).output_tokens for step in steps]


def _rows_of(session: Session, run_id: str) -> list[RunStepRow]:
    session.expire_all()
    steps = session.scalars(select(RunStepRow).order_by(RunStepRow.sequence)).all()
    return [step for step in steps if str(step.run_id) == run_id]


def _documents(session: Session) -> dict[str, int]:
    session.expire_all()
    rows = session.execute(
        select(ArtifactItemRow.kind, func.count())
        .where(ArtifactItemRow.deleted_at.is_(None))
        .group_by(ArtifactItemRow.kind)
    )
    return {str(kind): int(count) for kind, count in rows}


async def _run(client: AsyncClient, run_id: str) -> dict[str, Any]:
    return dict((await client.get(f"/runs/{run_id}")).json())


async def test_a_run_waits_for_a_worker_which_walks_it_to_its_end(
    client: AsyncClient, app: FastAPI
) -> None:
    run = await _send(client, app, await open_thread(client), [])
    assert run["status"] == RunStatus.QUEUED

    assert _work(app) == 1

    assert (await _run(client, run["id"]))["status"] == RunStatus.SUCCEEDED


async def test_a_review_frees_the_worker_and_its_answer_is_a_new_job(
    client: AsyncClient, app: FastAPI
) -> None:
    run = await _send(client, app, await open_thread(client), ["checkpoint_personas"])
    assert _work(app) == 1
    assert (await _run(client, run["id"]))["status"] == RunStatus.INTERRUPTED
    assert _work(app) == 0, "a run that waits for the user holds no worker"

    answer = await resume_run(
        client, run["id"], await pending_interrupt(client, run["id"]), option="approve"
    )
    assert answer.status_code == 202, answer.text

    assert _work(app) == 1
    assert (await _run(client, run["id"]))["status"] == RunStatus.SUCCEEDED


@pytest.mark.parametrize("commit", [1, 2, 3, 5, 8, 13, 21, 34, 55, 89, 144])
async def test_a_worker_that_stops_at_any_commit_is_followed_by_one_that_ends_the_run(
    client: AsyncClient, app: FastAPI, session: Session, commit: int
) -> None:
    whole = await _send(client, app, await open_thread(client), [])
    _work(app)
    expected_documents = _documents(session)
    expected_nodes = [node for node, _status in _steps(session, whole["id"])]
    project = await client.post("/projects", json={"name": "Again"})
    thread = await client.post(f"/projects/{project.json()['id']}/threads")

    run = await _send(client, app, str(thread.json()["id"]), [])
    script = DemoCalls()
    with patch.object(fake_data, "DemoCalls", lambda: script):
        if not _work_until_commit(app, commit, script):
            pytest.skip("the walk has fewer commits")
        _work(app)

    ended = await _run(client, run["id"])
    assert ended["status"] == RunStatus.SUCCEEDED, (ended.get("error"), _steps(session, run["id"]))
    steps = _steps(session, run["id"])
    assert [node for node, status in steps if status == StepStatus.SUCCEEDED] == expected_nodes
    assert len(steps) - len(expected_nodes) <= 1, "at most one step is done again"
    spent = _output_tokens_of_steps(session, _rows_of(session, run["id"]))
    total = (await _run(client, run["id"]))["usage"]["output_tokens"]
    assert total == sum(spent), "the run shows what the lost step cost too"
    twice = {kind: 2 * count for kind, count in expected_documents.items()}
    assert _documents(session) == twice, "the lost step left nothing in the documents"
    assert _run_jobs_left(session) == 0


async def test_the_answer_to_a_review_outlives_the_worker_that_took_it(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    run = await _send(client, app, await open_thread(client), ["checkpoint_analysis"])
    _work(app)
    before = len(_steps(session, run["id"]))
    words = "Merge the duplicates."
    answer = await resume_run(
        client,
        run["id"],
        await pending_interrupt(client, run["id"]),
        option="reject_reanalyse",
        feedback=words,
    )
    assert answer.status_code == 202, answer.text

    _stop_in(app)
    _work(app)

    steps = _steps(session, run["id"])
    # The review step waited, went on with the answer, and ended once, in the worker after.
    assert steps[before - 1] == ("checkpoint_analysis", StepStatus.SUCCEEDED)
    assert steps[before] == ("analyst", StepStatus.SUCCEEDED)
    assert StepStatus.FAILED not in {status for _node, status in steps}
    directives = session.scalars(
        select(DirectiveRow).where(DirectiveRow.human_decision_id.is_not(None))
    ).all()
    assert [directive.instruction for directive in directives] == [words]


async def test_a_message_that_a_lost_step_took_in_is_read_again(
    client: AsyncClient, app: FastAPI
) -> None:
    thread_id = await open_thread(client)
    await _send(client, app, thread_id, [])

    _stop_in(app, "intent_router")
    _work(app)

    sent = (await client.get(f"/threads/{thread_id}/messages")).json()["items"]
    assert {m["delivery"] for m in sent if m["author"] == "user"} <= {"delivered", "started_run"}


async def test_a_job_whose_review_was_answered_since_does_nothing(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    run = await _send(client, app, await open_thread(client), ["checkpoint_personas"])
    # The worker walks to the review and stops before it says that the job is done.
    former = _claim(app, NO_LEASE)
    assert former is not None
    _handler(app).run(former)
    again = _claim(app)
    assert again is not None
    answer = await resume_run(
        client, run["id"], await pending_interrupt(client, run["id"]), option="approve"
    )
    assert answer.status_code == 202, answer.text
    before = _steps(session, run["id"])

    _handler(app).run(again)

    assert _steps(session, run["id"]) == before


async def test_a_run_that_stops_each_of_its_workers_fails(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    run = await _send(client, app, await open_thread(client), [])
    _stop_in(app, "planner")
    claim = _claim(app)
    assert claim is not None

    _handler(app).gave_up(claim, "stopped")

    failed = await _run(client, run["id"])
    assert (failed["status"], failed["error"]["code"]) == ("failed", "server_restarted")
    last = session.scalars(select(RunEventRow).order_by(RunEventRow.sequence.desc())).first()
    assert last is not None
    assert last.type == "done"


async def test_a_worker_that_lost_the_run_writes_nothing_more(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    await _send(client, app, await open_thread(client), [])
    former = _claim(app, NO_LEASE)
    assert former is not None
    assert _claim(app) is not None, "another worker has the run now"

    with pytest.raises(Exception, match="ended"):
        _handler(app).run(former)

    assert (
        session.scalars(select(RunStepRow).join(RunRow).where(RunStepRow.node != "assistant")).all()
        == []
    )


async def test_the_run_that_waiting_messages_start_is_a_job_of_its_own(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    thread_id = await open_thread(client)
    first = await _send(client, app, thread_id, [])
    waiting = RunWalk.pending_messages  # the walk reads them at each step

    def only_at_the_end(walk: RunWalk) -> Any:
        return waiting(walk) if walk.run.status == RunStatus.SUCCEEDED else []

    with patch.object(RunWalk, "pending_messages", only_at_the_end):
        claim = _claim(app)
        assert claim is not None
        await _send(client, app, thread_id)
        _handler(app).run(claim)
    SqlJobQueue(container_of(app).sync_engine()).complete(claim)

    assert (await _run(client, first["id"]))["status"] == RunStatus.SUCCEEDED
    assert _run_jobs_left(session) == 1
    assert _work(app) == 1


async def test_the_cost_of_a_call_is_kept_when_the_worker_stops_right_after_it(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    run = await _send(client, app, await open_thread(client), [])
    claim = _claim(app, NO_LEASE)
    assert claim is not None
    record = RunCallHooks.after_call

    def stopping(gate: RunCallHooks, model_id: ModelId, usage: UsageTotals) -> None:
        record(gate, model_id, usage)
        raise _Stop

    with patch.object(RunCallHooks, "after_call", stopping), pytest.raises(_Stop):
        _handler(app).run(claim)
    paid = (await _run(client, run["id"]))["usage"]["output_tokens"]
    _work(app)

    lost = _rows_of(session, run["id"])[0]
    assert lost.status == StepStatus.FAILED
    assert [paid] == _output_tokens_of_steps(session, [lost])
    assert paid > 0
    whole = sum(_output_tokens_of_steps(session, _rows_of(session, run["id"])))
    assert (await _run(client, run["id"]))["usage"]["output_tokens"] == whole


@contextmanager
def _cancelled_before_the_turn(app: FastAPI, run_id: str) -> Iterator[None]:
    """A cancel ends just before the next transaction gets the lock of the thread."""

    def cancelling(thread_id: ThreadId) -> Select[UUID]:
        with make_sync_session_factory(container_of(app).sync_engine()).begin() as session:
            session.get_one(RunRow, UUID(run_id)).status = RunStatus.CANCELLED
        return lock_thread(thread_id)

    with patch.object(message_store, "lock_thread", cancelling):
        yield


async def test_a_walk_that_starts_does_not_bring_back_a_cancelled_run(
    client: AsyncClient, app: FastAPI
) -> None:
    run = await _send(client, app, await open_thread(client), [])

    with _cancelled_before_the_turn(app, run["id"]):
        RunExecution(
            container_of(app).sync_engine(),
            RunId(UUID(run["id"])),
            container_of(app).run_job_dependencies(),
        ).execute()

    assert (await _run(client, run["id"]))["status"] == RunStatus.CANCELLED


async def test_an_answer_to_a_review_does_not_bring_back_a_cancelled_run(
    client: AsyncClient, app: FastAPI
) -> None:
    run = await _send(client, app, await open_thread(client), ["checkpoint_personas"])
    assert _work(app) == 1
    review = await pending_interrupt(client, run["id"])

    with _cancelled_before_the_turn(app, run["id"]):
        answer = await resume_run(client, run["id"], review, option="approve")

    assert answer.status_code == 409, answer.text
    assert (await _run(client, run["id"]))["status"] == RunStatus.CANCELLED


async def test_a_walk_stops_on_the_costs_that_other_work_of_the_user_recorded(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    run = await _send(client, app, await open_thread(client), [])
    row = session.get_one(RunRow, UUID(run["id"]))
    session.add(BudgetRow(user_id=row.started_by, period=BudgetPeriod.MONTH, limit_usd=1.0))
    sync_cost_ledger(session).record(
        CostEntry(
            user_id=row.started_by,
            project_id=row.project_id,
            source=CostSource.ASSISTANT_REPLY,
            source_id=uuid4(),
            agent_role=None,
            model_id=None,
            usage=UsageTotals(cost_usd=1.5),
            occurred_at=utcnow(),
        )
    )
    session.commit()

    assert _work(app) == 1

    failed = await _run(client, run["id"])
    assert (failed["status"], failed["error"]["code"]) == ("failed", "budget_exceeded")


async def test_each_call_of_a_walk_is_a_cost_of_its_step(
    client: AsyncClient, app: FastAPI, session: Session
) -> None:
    run = await _send(client, app, await open_thread(client), [])
    assert _work(app) == 1

    steps = _rows_of(session, run["id"])
    entries = session.scalars(
        select(CostEntryRow).where(CostEntryRow.source_id.in_([step.id for step in steps]))
    ).all()
    calling = {step.id for step in steps if step.llm_calls > 0}
    assert calling
    assert {entry.source_id for entry in entries} == calling
    assert {entry.project_id for entry in entries} == {UUID(run["project_id"])}
    whole = sum(_output_tokens_of_steps(session, steps))
    assert (await _run(client, run["id"]))["usage"]["output_tokens"] == whole
