"""Replying to the messages of a thread as a job of the server.

Sending a message stores it and starts the run of the assistance workflow that replies to it; the
request ends there. The job asks the assistant what the message is. A message about the application
is replied to in that run. A message about the work of the project takes the run away and goes where
it always went: it starts a run of the main workflow, or waits as pending in the one that is
unfinished. A message that came while the assistant was replying to another waits, and is replied to
when that run ends, one after the other.

`ReplyContext` says how the work that follows is started, so the same job is done by a worker and
by the process of the API.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.accounts import accounts_facade
from khoailanggraph.modules.assistant import (
    DecisionKind,
    Watcher,
    assistant_recorder,
    assistant_service,
)
from khoailanggraph.modules.execution.infrastructure.tracing import walk_trace
from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.modules.runs import (
    UNFINISHED_RUN_STATUSES,
    NewRun,
    RunChoices,
    UnfinishedRunExistsError,
    choices_input,
    resolve_run_config,
    run_store,
)
from khoailanggraph.modules.threads import async_thread_message_store, threads_facade
from khoailanggraph.modules.usage import CostEntry, CostSource, UsageTotals, cost_ledger
from khoailanggraph.modules.workflow import (
    ASSISTANCE,
    ASSISTANT_ROLE,
    MAIN_WORKFLOW,
    latest_definition,
    stage_names,
)
from khoailanggraph.shared.jobs import LeaseLostError
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import RunId
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.model_access import ModelClients, Usage
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs import Run
    from khoailanggraph.modules.threads import MessageId, ThreadMessage, ThreadSnapshot
    from khoailanggraph.shared.settings import AssistantSettings, RunSettings
    from khoailanggraph.shared.types.aggregate_ids import ThreadId, UserId

logger = structlog.get_logger(__name__)


async def _run_now(session: AsyncSession, run_id: RunId, *, locked: bool = False) -> Run | None:
    """The run as it is stored now; with `locked`, under the lock of its thread."""

    def read(sync: Session) -> Run | None:
        runs = run_store(sync)
        return runs.locked(run_id) if locked else runs.current(run_id)

    return await session.run_sync(read)


STEP_LOST = "The process that answered stopped; the answer is written again."


@dataclass(frozen=True)
class ReplyJob:
    """A message to reply to, and the run of the assistant that replies to it."""

    user_id: UserId
    message_id: MessageId
    run_id: RunId
    choices: RunChoices = field(default_factory=RunChoices)


@dataclass(frozen=True)
class ReplyContext:
    """What a reply needs of the process that writes it. Both starts take the session that wrote
    the rows of what they start, and may commit it."""

    settings: RunSettings
    assistant: AssistantSettings
    clients: ModelClients
    open_session: Callable[[], AsyncSession]
    start_run: Callable[[AsyncSession, RunId], Awaitable[None]]
    start_reply: Callable[[AsyncSession, ReplyJob], Awaitable[None]]


@dataclass(frozen=True)
class MessageForWorkflow:
    """A message about the work of the project, with who sent it, where, and what they chose."""

    user_id: UserId
    thread: ThreadSnapshot
    project: ProjectSnapshot
    message: ThreadMessage
    choices: RunChoices


async def enter_workflow(
    context: ReplyContext, session: AsyncSession, sent: MessageForWorkflow
) -> None:
    """Hand a message about the work of the project to the main workflow: it starts a run, or
    waits as `pending` in the run of the thread that is unfinished."""
    user_id, thread, project, message = sent.user_id, sent.thread, sent.project, sent.message
    deliveries = async_thread_message_store(session).deliveries
    unfinished = await session.run_sync(
        lambda sync: run_store(sync).unfinished_of_thread(thread.id, MAIN_WORKFLOW.name)
    )
    if unfinished is not None:
        await deliveries.mark_pending([message.id], unfinished.id)
        return
    resolved = await resolve_run_config(
        session,
        project,
        user_id,
        context.settings,
        sent.choices,
    )
    new_run = NewRun(
        id=RunId(new_id()),
        thread_id=thread.id,
        project_id=thread.project_id,
        started_by=user_id,
        workflow_name=latest_definition().name,
        workflow_version=latest_definition().version,
        current_stage=stage_names.INTENT_ROUTING,
        config=resolved.model_dump(mode="json"),
        retry_of_run_id=None,
        retry_from_step_id=None,
        chosen_settings=choices_input(sent.choices),
    )
    try:
        run = await session.run_sync(lambda sync: run_store(sync).start(new_run))
    except UnfinishedRunExistsError as conflict:
        # Another request started the run of this thread first: the message waits for it.
        await deliveries.mark_pending([message.id], conflict.existing.id)
        return
    await deliveries.mark_started_run([message.id], run.id)
    await projects_facade(session).record_initial_message(project.id, message.id)
    await context.start_run(session, run.id)


class _RunWatcher(Watcher):
    """What the assistant tells its run while it works, kept as the run's rows as it goes: a call of
    a tool shows at once, and a message that came into the run is taken in for the next step."""

    def __init__(self, session: AsyncSession, run: Run, message: ThreadMessage) -> None:
        self._session = session
        self._run = run
        self._message = message
        # What the ledger of the costs holds of this reply so far.
        self._recorded = UsageTotals()

    async def called(self, tool: str, subject: str | None) -> None:
        await assistant_recorder.note_call(self._session, self._run, tool, subject)
        await self._session.commit()  # a page that asks for the run sees it now

    async def arrived(self) -> list[ThreadMessage]:
        taken = await assistant_recorder.take_arrived(self._session, self._run, self._message)
        if taken:
            await self._session.commit()
        return taken

    async def spent(self, model_id: str, usage: Usage) -> None:
        await assistant_recorder.record_usage(self._session, self._run, model_id, usage)
        await self._record_cost(model_id, usage)
        await self._session.commit()  # paid, whatever happens to the reply

    async def _record_cost(self, model_id: str, usage: Usage) -> None:
        """Keep in the ledger what the reply cost since the last time: `usage` is what it cost
        until now."""
        total = UsageTotals(**usage)
        added = total.minus(self._recorded)
        if added.is_zero():
            return
        await cost_ledger(self._session).record(
            CostEntry(
                user_id=self._run.started_by,
                project_id=self._run.project_id,
                source=CostSource.ASSISTANT_REPLY,
                source_id=self._message.id,
                agent_role=ASSISTANT_ROLE,
                model_id=ModelId(model_id) if model_id else None,
                usage=added,
                occurred_at=utcnow(),
            )
        )
        self._recorded = total


async def _reply_one(
    context: ReplyContext, session: AsyncSession, job: ReplyJob, *, is_retry: bool
) -> None:
    user_id = job.user_id
    has_user = await accounts_facade(session).has_user(user_id)
    store = async_thread_message_store(session)
    message = await store.reads.message(job.message_id)
    run = await _run_now(session, job.run_id)
    if not has_user or message is None or run is None or run.status not in UNFINISHED_RUN_STATUSES:
        return
    thread = await threads_facade(session).thread_of_any_owner(message.thread_id)
    if thread is None:
        return
    if is_retry:
        await assistant_recorder.begin_again(session, run, STEP_LOST)
        await session.commit()
    project = await projects_facade(session).open_project(thread.project_id, user_id)
    watcher = _RunWatcher(session, run, message)
    resolved = await resolve_run_config(session, project, user_id, context.settings, job.choices)
    asked = assistant_service.Asked(
        project,
        thread,
        message.content,
        user_id,
        context.settings,
        context.assistant,
        context.clients,
        resolved,
    )
    with walk_trace(
        run_id=run.id,
        thread_id=run.thread_id,
        project_id=run.project_id,
        workflow_name=run.workflow_name,
    ):
        outcome = await assistant_service.decide(session, asked, watcher)
    # The last calls of the decision are paid for, whatever comes of the reply.
    await watcher.spent(outcome.model_id, outcome.usage)
    run = await _run_now(session, job.run_id, locked=True)
    if run is None or run.status not in UNFINISHED_RUN_STATUSES:
        return  # cancelled meanwhile: neither replied to nor handed on
    if outcome.decision.kind != DecisionKind.WORKFLOW:
        await assistant_recorder.finish_reply(session, thread, run, outcome)
        return
    # What deciding cost is kept apart: a message about the work has no run of the assistant.
    cost = await assistant_recorder.record_usage(session, run, outcome.model_id, outcome.usage)
    await assistant_recorder.record_reply_cost(
        session, user_id, project, thread, replace(outcome, usage=cost)
    )
    await assistant_recorder.discard_reply(session, run)
    # The assistant read the messages that came meanwhile with this one, and they all are about the
    # work: each goes to the main workflow in the order it came.
    for sent in (message, *outcome.arrived):
        await store.deliveries.detach_from_run([sent.id])
        await enter_workflow(
            context, session, MessageForWorkflow(user_id, thread, project, sent, job.choices)
        )


async def _next_waiting(session: AsyncSession, thread_id: ThreadId) -> ThreadMessage | None:
    """The oldest message of the thread that waits for a run of the assistant that has ended, or
    that is gone because its message was about the work."""
    for waiting in await async_thread_message_store(session).reads.pending_messages(thread_id):
        run = None if waiting.run_id is None else await _run_now(session, waiting.run_id)
        if run is None or (
            run.workflow_name == ASSISTANCE.name and run.status not in UNFINISHED_RUN_STATUSES
        ):
            return waiting
    return None


async def _reply_next(context: ReplyContext, job: ReplyJob) -> None:
    """Start the reply to the message of the thread that waits longest, when one does."""
    async with context.open_session() as session:
        store = async_thread_message_store(session)
        message = await store.reads.message(job.message_id)
        thread = (
            None
            if message is None
            else await threads_facade(session).thread_of_any_owner(message.thread_id)
        )
        if thread is None or not await accounts_facade(session).has_user(job.user_id):
            return
        await store.writes.lock_thread(thread.id)
        waiting = await _next_waiting(session, thread.id)
        if waiting is None:
            return
        await store.deliveries.mark_delivered([waiting.id])
        try:
            run = await assistant_recorder.start_reply(session, job.user_id, thread, waiting)
        except UnfinishedRunExistsError:
            # Another job replies in this thread now, and looks for the messages that wait when its
            # run ends.
            await session.rollback()
            return
        # What the sender of a message that waited chose is not kept: it takes the defaults.
        await context.start_reply(session, ReplyJob(job.user_id, waiting.id, run.id))
        await session.commit()


async def reply_to_message(context: ReplyContext, job: ReplyJob, *, is_retry: bool = False) -> None:
    """Reply to a message, then start the reply to the next one that waits in its thread.
    `is_retry` says that a process began this reply and stopped; a reply that had ended stays."""
    async with context.open_session() as session:
        try:
            await _reply_one(context, session, job, is_retry=is_retry)
            await session.commit()
        except LeaseLostError:
            raise  # another worker replies now
        except Exception as exc:
            await session.rollback()
            logger.exception("assistant job failed", run_id=str(job.run_id))
            await _fail(session, job, f"{type(exc).__name__}: {str(exc)[:200]}")
    await _reply_next(context, job)


async def give_up(context: ReplyContext, job: ReplyJob, reason: str) -> None:
    """End a reply that no process could write, and go on with the next message."""
    async with context.open_session() as session:
        await _fail(session, job, reason)
    await _reply_next(context, job)


async def _fail(session: AsyncSession, job: ReplyJob, reason: str) -> None:
    run = await _run_now(session, job.run_id, locked=True)
    if run is not None and run.status in UNFINISHED_RUN_STATUSES:
        await assistant_recorder.fail_reply(session, run, reason)
        await session.commit()
