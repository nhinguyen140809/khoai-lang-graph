"""The turns of the assistant as jobs of a worker: each takes one message of the user, and answers
it or hands it to the main workflow."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING
from uuid import UUID

import structlog

from khoailanggraph.features.runs.answering import Answer, AnswerContext, answer_message, give_up
from khoailanggraph.features.runs.config import choices_input, choices_of
from khoailanggraph.features.runs.job_kinds import ASSISTANT_TURN_JOB
from khoailanggraph.features.runs.jobs import GIVEN_UP, enqueue_run
from khoailanggraph.platform.db import make_async_engine, make_session_factory
from khoailanggraph.platform.jobs import enqueue
from khoailanggraph.platform.json_bytes import json_bytes

if TYPE_CHECKING:
    from collections.abc import AsyncIterator

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.runs.job_dependencies import ReplyJobDependencies
    from khoailanggraph.platform.jobs import Claim
    from khoailanggraph.settings import DatabaseSettings


def enqueue_assistant_turn(session: AsyncSession, answer: Answer) -> None:
    """Have the assistant take a message in a worker."""
    ids = {
        "user_id": str(answer.user_id),
        "message_id": str(answer.message_id),
        "run_id": str(answer.run_id),
    }
    enqueue(session, ASSISTANT_TURN_JOB, {**ids, "input": choices_input(answer.choices)})


class AssistantTurnJobHandler:
    """Takes the message of a job: answers it, or hands it to the main workflow."""

    def __init__(self, dependencies: ReplyJobDependencies, database: DatabaseSettings) -> None:
        self._dependencies = dependencies
        self._database = database

    def run(self, claim: Claim) -> None:  # noqa: D102 - see JobHandler
        asyncio.run(self._run(claim))

    def gave_up(self, claim: Claim, error: str) -> None:  # noqa: ARG002, D102 - see JobHandler
        asyncio.run(self._gave_up(claim))

    async def _run(self, claim: Claim) -> None:
        answer = _answer_of(claim)
        with structlog.contextvars.bound_contextvars(run_id=str(answer.run_id)):
            async with self._context(claim) as context:
                await answer_message(context, answer, is_retry=claim.attempt > 1)

    async def _gave_up(self, claim: Claim) -> None:
        async with self._context(claim) as context:
            await give_up(context, _answer_of(claim), GIVEN_UP)

    @asynccontextmanager
    async def _context(self, claim: Claim) -> AsyncIterator[AnswerContext]:
        """What the answer is written with. Each job has its own event loop, and the connections of
        an async engine belong to one loop, so each job has its own engine too."""
        engine = make_async_engine(self._database)
        sessions = make_session_factory(engine)

        def open_session() -> AsyncSession:
            session = sessions()
            claim.guard(session.sync_session)
            return session

        try:
            yield AnswerContext(
                self._dependencies.runs,
                self._dependencies.assistant,
                self._dependencies.model_clients(),
                open_session,
                _start_run,
                _start_answer,
            )
        finally:
            await engine.dispose()


async def _start_run(session: AsyncSession, run_id: UUID) -> None:  # noqa: RUF029 - every starter of an answer is awaited
    enqueue_run(session, run_id)


async def _start_answer(session: AsyncSession, answer: Answer) -> None:  # noqa: RUF029 - every starter of an answer is awaited
    enqueue_assistant_turn(session, answer)


def _answer_of(claim: Claim) -> Answer:
    payload = claim.payload
    return Answer(
        user_id=UUID(str(payload["user_id"])),
        message_id=UUID(str(payload["message_id"])),
        run_id=UUID(str(payload["run_id"])),
        choices=choices_of(json_bytes(payload["input"])),
    )
