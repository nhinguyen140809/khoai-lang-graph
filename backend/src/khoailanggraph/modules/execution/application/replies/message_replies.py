"""Replying to the messages of a thread.

Sending a message stores it and starts the run of the assistance workflow that replies to it; the
request ends there. The reply asks the assistant what the message is. A message about the
application is replied to in that run. A message about the work of the project takes the run away
and goes where it always went: it starts a run of the main workflow, or waits as pending in the one
that is unfinished. A message that came while the assistant was replying to another waits, and is
replied to when that run ends, one after the other. After each reply, the summary of the older
messages of the thread is brought up to date apart from the reply, so that nobody waits for it.

`ReplyTransaction` says how the work that follows is started, so the same reply is written by a
worker and by the process of the API.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import structlog

from khoailanggraph.modules.assistant import DecisionKind, Watcher
from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob, SentMessage
from khoailanggraph.modules.execution.application.replies.thread_summary import ThreadSummaryJob
from khoailanggraph.modules.execution.domain import messages
from khoailanggraph.modules.runs import UNFINISHED_RUN_STATUSES, NewRun, UnfinishedRunExistsError
from khoailanggraph.modules.workflow import (
    ASSISTANCE,
    MAIN_WORKFLOW,
    latest_definition,
    stage_names,
)
from khoailanggraph.shared.kernel.aggregate_ids import RunId

if TYPE_CHECKING:
    from collections.abc import Callable
    from contextlib import AbstractAsyncContextManager, AbstractContextManager

    from khoailanggraph.modules.execution.application.replies.ports import ReplyTransaction
    from khoailanggraph.modules.runs import Run
    from khoailanggraph.modules.threads import ThreadMessage
    from khoailanggraph.modules.usage import UsageTotals
    from khoailanggraph.shared.ids.id_source import IdSource
    from khoailanggraph.shared.kernel.aggregate_ids import ThreadId

logger = structlog.get_logger(__name__)

# How much of the text of an error a failed reply keeps as its reason.
FAILURE_REASON_CHARS = 200

type OpenReplyTransaction = Callable[[], AbstractAsyncContextManager[ReplyTransaction]]
type ReplyTrace = Callable[[Run], AbstractContextManager[object]]


class MessageReplies:
    """Replies to the messages of the threads, one after the other in each thread."""

    def __init__(
        self,
        open_transaction: OpenReplyTransaction,
        *,
        new_id: IdSource,
        trace: ReplyTrace,
        handed_over_errors: tuple[type[Exception], ...],
    ) -> None:
        """`trace` follows the decision of the assistant in the trace of its run;
        `handed_over_errors` are the errors that say another process writes the reply now, which
        pass on untouched."""
        self._open_transaction = open_transaction
        self._new_id = new_id
        self._trace = trace
        self._handed_over_errors = handed_over_errors

    async def reply_to_message(self, job: ReplyJob, *, is_retry: bool = False) -> None:
        """Reply to a message, then start the reply to the next one that waits in its thread.
        `is_retry` says that a process began this reply and stopped; a reply that had ended
        stays."""
        async with self._open_transaction() as transaction:
            try:
                await self._reply_one(transaction, job, is_retry=is_retry)
                await transaction.commit()
            except self._handed_over_errors:
                raise
            except Exception as exc:
                await transaction.rollback()
                logger.exception("assistant job failed", run_id=str(job.run_id))
                reason = f"{type(exc).__name__}: {str(exc)[:FAILURE_REASON_CHARS]}"
                await _fail(transaction, job, reason)
        await self._reply_next(job)

    async def give_up(self, job: ReplyJob, reason: str) -> None:
        """End a reply that no process could write, and go on with the next message."""
        async with self._open_transaction() as transaction:
            await _fail(transaction, job, reason)
        await self._reply_next(job)

    async def _enter_workflow(self, transaction: ReplyTransaction, sent: SentMessage) -> None:
        """Hand a message about the work of the project to the main workflow: it starts a run, or
        waits as `pending` in the run of the thread that is unfinished."""
        thread, message = sent.thread, sent.message
        deliveries = transaction.stores.messages.deliveries
        unfinished = await transaction.stores.runs.unfinished_run_of_thread(
            thread.id, MAIN_WORKFLOW.name
        )
        if unfinished is not None:
            await deliveries.mark_pending([message.id], unfinished.id)
            return
        config = await transaction.resolve_config(sent.project, sent.user_id, sent.choices)
        definition = latest_definition()
        new_run = NewRun(
            id=RunId(self._new_id()),
            thread_id=thread.id,
            project_id=thread.project_id,
            started_by=sent.user_id,
            workflow_name=definition.name,
            workflow_version=definition.version,
            current_stage=stage_names.INTENT_ROUTING,
            config=config.model_dump(mode="json"),
            retry_of_run_id=None,
            retry_from_step_id=None,
            choices=sent.choices,
        )
        try:
            run = await transaction.stores.runs.create_run(new_run)
        except UnfinishedRunExistsError as conflict:
            # Another request started the run of this thread first: the message waits for it.
            await deliveries.mark_pending([message.id], conflict.existing.id)
            return
        await deliveries.mark_started_run([message.id], run.id)
        await transaction.stores.projects.record_initial_message(sent.project.id, message.id)
        await transaction.start_run(run.id)

    async def _reply_one(
        self, transaction: ReplyTransaction, job: ReplyJob, *, is_retry: bool
    ) -> None:
        user_id = job.user_id
        has_user = await transaction.stores.accounts.has_user(user_id)
        message = await transaction.stores.messages.reads.message(job.message_id)
        run = await transaction.stores.runs.run_now(job.run_id)
        if (
            not has_user
            or message is None
            or run is None
            or run.status not in UNFINISHED_RUN_STATUSES
        ):
            return
        thread = await transaction.stores.threads.thread_of_any_owner(message.thread_id)
        if thread is None:
            return
        if is_retry:
            await transaction.stores.recorder.begin_again(run, messages.REPLY_LOST)
            await transaction.commit()
        project = await transaction.stores.projects.open_project(thread.project_id, user_id)
        sent = SentMessage(user_id, thread, project, message, job.choices)
        watcher = _RunWatcher(transaction, run, message)
        config = await transaction.resolve_config(project, user_id, job.choices)
        with self._trace(run):
            outcome = await transaction.decide(sent, config, watcher)
        # The last calls of the decision are paid for, whatever comes of the reply.
        await watcher.spent(outcome.model_id, outcome.usage)
        run = await transaction.stores.runs.run_now(job.run_id, locked=True)
        if run is None or run.status not in UNFINISHED_RUN_STATUSES:
            return  # cancelled meanwhile: neither replied to nor handed on
        recorder = transaction.stores.recorder
        summary_job = ThreadSummaryJob(user_id, thread.project_id, thread.id)
        if outcome.decision.kind != DecisionKind.WORKFLOW:
            await recorder.finish(thread, run, outcome)
            await transaction.start_thread_summary(summary_job)
            return
        # The costs of the run stay in the ledger when the run is removed: a message about the work
        # has no run of the assistant.
        await recorder.record_cost(run, outcome.model_id, outcome.usage)
        await recorder.record_handed_on(user_id, project, thread, outcome)
        await recorder.discard(run)
        # The assistant read the messages that came meanwhile with this one, and they all are about
        # the work: each goes to the main workflow in the order it came.
        for arrived in (message, *outcome.arrived):
            await transaction.stores.messages.deliveries.detach_from_run([arrived.id])
            await self._enter_workflow(
                transaction, SentMessage(user_id, thread, project, arrived, job.choices)
            )
        await transaction.start_thread_summary(summary_job)

    async def _reply_next(self, job: ReplyJob) -> None:
        """Start the reply to the message of the thread that waits longest, when one does."""
        async with self._open_transaction() as transaction:
            store = transaction.stores.messages
            message = await store.reads.message(job.message_id)
            thread = (
                None
                if message is None
                else await transaction.stores.threads.thread_of_any_owner(message.thread_id)
            )
            if thread is None or not await transaction.stores.accounts.has_user(job.user_id):
                return
            await store.writes.lock_thread(thread.id)
            waiting = await _next_waiting(transaction, thread.id)
            if waiting is None:
                return
            await store.deliveries.mark_delivered([waiting.id])
            try:
                run = await transaction.stores.recorder.start(job.user_id, thread, waiting)
            except UnfinishedRunExistsError:
                # Another job replies in this thread now, and looks for the messages that wait when
                # its run ends.
                await transaction.rollback()
                return
            # What the sender of a message that waited chose is not kept: it takes the defaults.
            await transaction.start_reply(ReplyJob(job.user_id, waiting.id, run.id))
            await transaction.commit()


class _RunWatcher(Watcher):
    """What the assistant tells its run while it works, kept as the run's rows as it goes: a call
    of a tool shows at once, and a message that came into the run is taken in for the next step."""

    def __init__(self, transaction: ReplyTransaction, run: Run, message: ThreadMessage) -> None:
        self._transaction = transaction
        self._run = run
        self._message = message

    async def called(self, tool: str, subject: str | None) -> None:
        await self._transaction.stores.recorder.note_call(self._run, tool, subject)
        await self._transaction.commit()  # a request that reads the run sees it now

    async def arrived(self) -> list[ThreadMessage]:
        taken = await self._transaction.stores.recorder.take_arrived(self._run, self._message)
        if taken:
            await self._transaction.commit()
        return taken

    async def spent(self, model_id: str, usage: UsageTotals) -> None:
        await self._transaction.stores.recorder.record_cost(self._run, model_id, usage)
        await self._transaction.commit()  # paid, whatever happens to the reply


async def _next_waiting(transaction: ReplyTransaction, thread_id: ThreadId) -> ThreadMessage | None:
    """The oldest message of the thread that waits for a run of the assistant that has ended, or
    that is gone because its message was about the work."""
    for waiting in await transaction.stores.messages.reads.pending_messages(thread_id):
        run = (
            None
            if waiting.run_id is None
            else await transaction.stores.runs.run_now(waiting.run_id)
        )
        if run is None or (
            run.workflow_name == ASSISTANCE.name and run.status not in UNFINISHED_RUN_STATUSES
        ):
            return waiting
    return None


async def _fail(transaction: ReplyTransaction, job: ReplyJob, reason: str) -> None:
    run = await transaction.stores.runs.run_now(job.run_id, locked=True)
    if run is not None and run.status in UNFINISHED_RUN_STATUSES:
        await transaction.stores.recorder.fail(run, reason)
        await transaction.commit()
