"""Answering the messages of a thread as a job of the server.

Sending a message stores it and starts the run of the assistance workflow that answers it; the
request ends there. The job asks the assistant what the message is. A message about the application
is answered in that run. A message about the work of the project takes the run away and goes where
it always went: it starts a run of the main workflow, or waits as pending in the one that is
unfinished. A message that came while the assistant was answering another waits, and is answered
when that run ends, one after the other.

`AnswerContext` says how the work that follows is started, so the same job is done by a worker and
by the process of the API.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import structlog
from sqlalchemy import and_, or_, select

from khoailanggraph.agents import workflows
from khoailanggraph.domain.run_config import RunConfig
from khoailanggraph.domain.statuses import (
    UNFINISHED_RUN_STATUSES,
    MessageAuthor,
    MessageDelivery,
    RunStatus,
)
from khoailanggraph.features.assistant import DecisionKind, recorder
from khoailanggraph.features.assistant import service as assistant_service
from khoailanggraph.features.me.models import UserRow
from khoailanggraph.features.projects import service as projects_service
from khoailanggraph.features.runs import config as run_config_rules
from khoailanggraph.features.runs import service
from khoailanggraph.features.runs.config import RunChoices
from khoailanggraph.features.runs.models import RunRow
from khoailanggraph.features.runs.tracing import walk_trace
from khoailanggraph.features.runs.turn import run_in_turn
from khoailanggraph.features.threads import thread_turn
from khoailanggraph.features.threads.models import MessageRow, ThreadRow
from khoailanggraph.platform.ids import new_id
from khoailanggraph.platform.jobs import LeaseLostError
from khoailanggraph.platform.json_bytes import json_bytes

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.features.projects.models import ProjectRow
    from khoailanggraph.llm import ModelClients
    from khoailanggraph.llm.usage import Usage
    from khoailanggraph.settings import AssistantSettings, RunSettings

logger = structlog.get_logger(__name__)

STEP_LOST = "The process that answered stopped; the answer is written again."


@dataclass(frozen=True)
class Answer:
    """A message to answer, and the run of the assistant that answers it."""

    user_id: UUID
    message_id: UUID
    run_id: UUID
    choices: RunChoices = field(default_factory=RunChoices)


@dataclass(frozen=True)
class AnswerContext:
    """What an answer needs of the process that writes it. Both starts take the session that wrote
    the rows of what they start, and may commit it."""

    settings: RunSettings
    assistant: AssistantSettings
    clients: ModelClients
    open_session: Callable[[], AsyncSession]
    start_run: Callable[[AsyncSession, UUID], Awaitable[None]]
    start_answer: Callable[[AsyncSession, Answer], Awaitable[None]]


@dataclass(frozen=True)
class Turn:
    """The rows that a message is handled with."""

    user: UserRow
    thread: ThreadRow
    project: ProjectRow
    message: MessageRow
    choices: RunChoices


async def enter_workflow(context: AnswerContext, session: AsyncSession, turn: Turn) -> None:
    """Hand a message about the work of the project to the main workflow: it starts a run, or
    waits as `pending` in the run of the thread that is unfinished."""
    user, thread, project, message = turn.user, turn.thread, turn.project, turn.message
    unfinished = await service.unfinished_run_of_thread(
        session, thread.id, workflows.MAIN_WORKFLOW.name
    )
    if unfinished is not None:
        message.run_id = unfinished.id
        message.delivery = MessageDelivery.PENDING
        return
    resolved = await run_config_rules.resolve_run_config(
        session,
        project,
        user.id,
        context.settings,
        turn.choices,
    )
    try:
        run = await service.create_run(
            session,
            thread.id,
            lambda number: RunRow(
                id=new_id(),
                thread_id=thread.id,
                project_id=thread.project_id,
                number=number,
                started_by=user.id,
                workflow_name=service.WF_NAME,
                workflow_version=service.WF_VERSION,
                status=RunStatus.QUEUED,
                current_stage="intent_routing",
                run_config_json=json_bytes(resolved),
                input_json=json_bytes(run_config_rules.choices_input(turn.choices)),
                usage_json=json_bytes(service.ZERO_USAGE),
            ),
        )
    except service.RunConflictError as conflict:
        # Another request started the run of this thread first: the message waits for it.
        message.run_id = conflict.existing.id
        message.delivery = MessageDelivery.PENDING
        return
    message.run_id = run.id
    message.delivery = MessageDelivery.STARTED_RUN
    if project.initial_message_id is None:
        project.initial_message_id = message.id
    await context.start_run(session, run.id)


class _RunWatcher:
    """What the assistant tells its run while it works, kept as the run's rows as it goes: a call of
    a tool shows at once, and a message that came into the run is taken in for the next step."""

    def __init__(self, session: AsyncSession, run: RunRow, message: MessageRow) -> None:
        self._session = session
        self._run = run
        self._message = message

    async def called(self, tool: str, subject: str | None) -> None:
        await recorder.note_call(self._session, self._run, tool, subject)
        await self._session.commit()  # a page that asks for the run sees it now

    async def arrived(self) -> list[MessageRow]:
        taken = await recorder.take_arrived(self._session, self._run, self._message)
        if taken:
            await self._session.commit()
        return taken

    async def spent(self, model_id: str, usage: Usage) -> None:
        await recorder.record_usage(self._session, self._run, model_id, usage)
        await self._session.commit()  # paid, whatever happens to the answer


async def _answer_one(
    context: AnswerContext, session: AsyncSession, answer: Answer, *, is_retry: bool
) -> None:
    user = await session.get(UserRow, answer.user_id)
    message = await session.get(MessageRow, answer.message_id)
    run = await session.get(RunRow, answer.run_id)
    if user is None or message is None or run is None or run.status not in UNFINISHED_RUN_STATUSES:
        return
    thread = await session.get(ThreadRow, message.thread_id)
    if thread is None:
        return
    if is_retry:
        await recorder.begin_again(session, run, STEP_LOST)
        await session.commit()
    project = await projects_service.own_project_row(session, thread.project_id, user)
    watcher = _RunWatcher(session, run, message)
    resolved = await run_config_rules.resolve_run_config(
        session, project, user.id, context.settings, answer.choices
    )
    asked = assistant_service.Asked(
        project,
        thread,
        message.content,
        user,
        context.settings,
        context.assistant,
        context.clients,
        RunConfig.model_validate(resolved),
    )
    with walk_trace(run):
        outcome = await assistant_service.decide(session, asked, watcher)
    run = await session.run_sync(run_in_turn, answer.run_id)
    if run is None or run.status not in UNFINISHED_RUN_STATUSES:
        return  # cancelled meanwhile: neither answered nor handed on
    if outcome.decision.kind != DecisionKind.WORKFLOW:
        await recorder.finish_answer(session, thread, run, outcome)
        return
    # What deciding cost is kept apart: a message about the work has no run of the assistant.
    cost = await recorder.record_usage(session, run, outcome.model_id, outcome.usage)
    await assistant_service.record_turn(
        session, user, project, thread, replace(outcome, usage=cost)
    )
    await recorder.discard_answer(session, run)
    # The assistant read the messages that came meanwhile with this one, and they all are about the
    # work: each goes to the main workflow in the order it came.
    for sent in (message, *outcome.arrived):
        sent.run_id = None
        sent.delivered_in_step_id = None
        await enter_workflow(context, session, Turn(user, thread, project, sent, answer.choices))


async def _next_waiting(session: AsyncSession, thread_id: UUID) -> MessageRow | None:
    """The oldest message of the thread that waits for a run of the assistant that has ended, or
    that is gone because its message was about the work."""
    ended = and_(
        RunRow.workflow_name == workflows.ASSISTANCE.name,
        RunRow.status.not_in(UNFINISHED_RUN_STATUSES),
    )
    return await session.scalar(
        select(MessageRow)
        .outerjoin(RunRow, RunRow.id == MessageRow.run_id)
        .where(
            MessageRow.thread_id == thread_id,
            MessageRow.author == MessageAuthor.USER,
            MessageRow.delivery == MessageDelivery.PENDING,
            or_(RunRow.id.is_(None), ended),
        )
        .order_by(MessageRow.sequence)
        .limit(1)
    )


async def _answer_next(context: AnswerContext, answer: Answer) -> None:
    """Start the answer to the message of the thread that waits longest, when one does."""
    async with context.open_session() as session:
        message = await session.get(MessageRow, answer.message_id)
        thread = None if message is None else await session.get(ThreadRow, message.thread_id)
        user = await session.get(UserRow, answer.user_id)
        if thread is None or user is None:
            return
        await session.execute(thread_turn(thread.id))
        waiting = await _next_waiting(session, thread.id)
        if waiting is None:
            return
        waiting.delivery = MessageDelivery.DELIVERED
        try:
            run = await recorder.start_answer(session, user, thread, waiting)
        except service.RunConflictError:
            # Another job answers this thread now, and looks for the messages that wait when its
            # run ends.
            await session.rollback()
            return
        # What the sender of a message that waited chose is not kept: it takes the defaults.
        await context.start_answer(session, Answer(user.id, waiting.id, run.id))
        await session.commit()


async def answer_message(context: AnswerContext, answer: Answer, *, is_retry: bool = False) -> None:
    """Answer a message, then start the answer to the next one that waits in its thread.
    `is_retry` says that a process began this answer and stopped; an answer that had ended stays."""
    async with context.open_session() as session:
        try:
            await _answer_one(context, session, answer, is_retry=is_retry)
            await session.commit()
        except LeaseLostError:
            raise  # another worker answers now
        except Exception as exc:
            await session.rollback()
            logger.exception("assistant job failed", run_id=str(answer.run_id))
            await _fail(session, answer, f"{type(exc).__name__}: {str(exc)[:200]}")
    await _answer_next(context, answer)


async def give_up(context: AnswerContext, answer: Answer, reason: str) -> None:
    """End an answer that no process could write, and go on with the next message."""
    async with context.open_session() as session:
        await _fail(session, answer, reason)
    await _answer_next(context, answer)


async def _fail(session: AsyncSession, answer: Answer, reason: str) -> None:
    run = await session.run_sync(run_in_turn, answer.run_id)
    if run is not None and run.status in UNFINISHED_RUN_STATUSES:
        await recorder.fail_answer(session, run, reason)
        await session.commit()
