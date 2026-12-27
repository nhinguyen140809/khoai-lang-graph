"""The summaries of the threads, made after a reply: in a worker as a job of the outbox, written in
the transaction of the reply, or in the process of the API once the reply is committed."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

import structlog

from khoailanggraph.modules.execution.application.replies.thread_summary import (
    ThreadSummaryJob,
    ThreadSummaryStores,
    summarize_thread,
)
from khoailanggraph.modules.execution.infrastructure.job_kinds import THREAD_SUMMARY_JOB
from khoailanggraph.modules.runs.adapters import memory_summary_store, run_role_models
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.modules.workflow import ASSISTANCE
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.jobs import JobHandler, enqueue
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, ThreadId
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.user_id import parse_user_id

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy import Engine
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.model_access import ModelClients
    from khoailanggraph.shared.jobs import Claim

logger = structlog.get_logger(__name__)


def enqueue_thread_summary(session: AsyncSession, job: ThreadSummaryJob) -> None:
    """Have a worker bring the summary of the thread up to date, once `session` commits."""
    enqueue(
        session,
        THREAD_SUMMARY_JOB,
        {
            "user_id": str(job.user_id),
            "project_id": str(job.project_id),
            "thread_id": str(job.thread_id),
        },
    )


def summarize_thread_in(
    engine: Engine,
    job: ThreadSummaryJob,
    clients: ModelClients,
    guard: Callable[[Session], None] | None = None,
) -> None:
    """Bring the summary of the thread up to date in a transaction of its own over `engine`."""
    with make_sync_session_factory(engine)() as session:
        if guard is not None:
            guard(session)
        stores = ThreadSummaryStores(
            thread_message_store(session).reads,
            memory_summary_store(session),
            sync_cost_ledger(session),
        )
        role_models = run_role_models()
        summarize_thread(
            job,
            stores,
            lambda hooks: clients.of_role(ASSISTANCE.agent_role, role_models, hooks),
            clock=utcnow,
            new_id=new_id,
        )
        session.commit()


class ThreadSummaryJobHandler(JobHandler):
    """Brings the summary of the thread of a job up to date. A job done twice keeps one summary,
    since the second finds nothing due."""

    def __init__(self, engine: Engine, model_clients: Callable[[], ModelClients]) -> None:
        self._engine = engine
        self._model_clients = model_clients

    def run(self, claim: Claim) -> None:  # noqa: D102 - see JobHandler
        summarize_thread_in(
            self._engine, _thread_summary_job_of(claim), self._model_clients(), claim.guard
        )

    def gave_up(self, claim: Claim, error: str) -> None:  # noqa: D102, PLR6301 - see JobHandler
        # Nothing waits for a summary: the readers go on reading the messages word for word.
        logger.warning("thread summary not made", thread_id=claim.payload["thread_id"], error=error)


def _thread_summary_job_of(claim: Claim) -> ThreadSummaryJob:
    payload = claim.payload
    return ThreadSummaryJob(
        user_id=parse_user_id(str(payload["user_id"])),
        project_id=ProjectId(UUID(str(payload["project_id"]))),
        thread_id=ThreadId(UUID(str(payload["thread_id"]))),
    )
