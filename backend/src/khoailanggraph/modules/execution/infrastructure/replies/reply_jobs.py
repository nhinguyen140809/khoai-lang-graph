"""The replies of the assistant as jobs of a worker: each takes one message of the user, and replies
to it or hands it to the main workflow."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING
from uuid import UUID

import structlog

from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob
from khoailanggraph.modules.execution.domain import messages
from khoailanggraph.modules.execution.infrastructure.job_kinds import REPLY_JOB, RUN_ID_FIELD
from khoailanggraph.modules.execution.infrastructure.replies.replying import (
    ReplyProcess,
    message_replies,
)
from khoailanggraph.modules.execution.infrastructure.replies.thread_summaries import (
    enqueue_thread_summary,
)
from khoailanggraph.modules.execution.infrastructure.walk.run_jobs import enqueue_run
from khoailanggraph.modules.runs.adapters import choices_input, choices_of
from khoailanggraph.modules.threads import MessageId
from khoailanggraph.shared.database.db import make_async_engine, make_session_factory
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.jobs import JobHandler, enqueue
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.types.user_id import parse_user_id

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.execution.application.replies.thread_summary import (
        ThreadSummaryJob,
    )
    from khoailanggraph.modules.execution.infrastructure.run_context.job_dependencies import (
        ReplyJobDependencies,
    )
    from khoailanggraph.shared.jobs import Claim
    from khoailanggraph.shared.settings import DatabaseSettings


def enqueue_reply(session: AsyncSession, job: ReplyJob) -> None:
    """Have the assistant take a message in a worker."""
    enqueue(session, REPLY_JOB, reply_payload(job))


def reply_payload(job: ReplyJob) -> dict[str, object]:
    """The payload of the job of a reply; its run is under the field that every run job has."""
    ids = {
        "user_id": str(job.user_id),
        "message_id": str(job.message_id),
        RUN_ID_FIELD: str(job.run_id),
    }
    return {**ids, "input": choices_input(job.choices)}


class ReplyJobHandler(JobHandler):
    """Takes the message of a job: replies to it, or hands it to the main workflow."""

    def __init__(self, dependencies: ReplyJobDependencies, database: DatabaseSettings) -> None:
        self._dependencies = dependencies
        self._database = database

    def run(self, claim: Claim) -> None:  # noqa: D102 - see JobHandler
        asyncio.run(self._run(claim))

    def gave_up(self, claim: Claim, error: str) -> None:  # noqa: ARG002, D102 - see JobHandler
        asyncio.run(self._gave_up(claim))

    async def _run(self, claim: Claim) -> None:
        job = _reply_job_of(claim)
        with structlog.contextvars.bound_contextvars(run_id=str(job.run_id)):
            async with self._process(claim) as process:
                await message_replies(process).reply_to_message(job, is_retry=claim.attempt > 1)

    async def _gave_up(self, claim: Claim) -> None:
        async with self._process(claim) as process:
            await message_replies(process).give_up(_reply_job_of(claim), messages.GIVEN_UP)

    @asynccontextmanager
    async def _process(self, claim: Claim) -> AsyncIterator[ReplyProcess]:
        """What the reply is written with. Each job has its own event loop, and the connections of
        an async engine belong to one loop, so each job has its own engine too."""
        engine = make_async_engine(self._database)
        sessions = make_session_factory(engine)

        def open_session() -> AsyncSession:
            session = sessions()
            claim.guard(session.sync_session)
            return session

        try:
            yield ReplyProcess(
                self._dependencies.runs,
                self._dependencies.usage,
                self._dependencies.assistant,
                self._dependencies.model_clients(),
                open_session,
                _start_run,
                _start_reply,
                _start_thread_summary,
            )
        finally:
            await engine.dispose()


async def _start_run(session: AsyncSession, run_id: RunId) -> None:  # noqa: RUF029 - every starter of a reply is awaited
    enqueue_run(session, run_id)


async def _start_reply(session: AsyncSession, job: ReplyJob) -> None:  # noqa: RUF029 - every starter of a reply is awaited
    enqueue_reply(session, job)


async def _start_thread_summary(session: AsyncSession, job: ThreadSummaryJob) -> None:  # noqa: RUF029 - every starter of a reply is awaited
    enqueue_thread_summary(session, job)


def _reply_job_of(claim: Claim) -> ReplyJob:
    payload = claim.payload
    return ReplyJob(
        user_id=parse_user_id(str(payload["user_id"])),
        message_id=MessageId(UUID(str(payload["message_id"]))),
        run_id=RunId(UUID(str(payload[RUN_ID_FIELD]))),
        choices=choices_of(json_bytes(payload["input"])),
    )
