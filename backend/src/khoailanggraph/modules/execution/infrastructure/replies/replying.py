"""The replies to the messages of the threads, written by a worker or by the process of the API:
the transaction of a reply over a database session, and the use case built over it."""

from __future__ import annotations

from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.adapters import accounts_facade
from khoailanggraph.modules.assistant.adapters import assistant_service
from khoailanggraph.modules.execution.application.replies.message_replies import MessageReplies
from khoailanggraph.modules.execution.application.replies.ports import (
    ReplyRuns,
    ReplyStores,
    ReplyTransaction,
)
from khoailanggraph.modules.execution.infrastructure.recording.tracing import walk_trace
from khoailanggraph.modules.execution.infrastructure.replies.reply_run_recording import (
    reply_run_recording,
)
from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs.adapters import run_config_resolver, run_store
from khoailanggraph.modules.threads.adapters import async_thread_message_store, threads_facade
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.jobs import LeaseLostError

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Awaitable, Callable
    from contextlib import AbstractContextManager

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.assistant import AssistantOutcome, Watcher
    from khoailanggraph.modules.assistant.adapters import AssistantSettings
    from khoailanggraph.modules.execution.application.replies.reply_job import ReplyJob, SentMessage
    from khoailanggraph.modules.execution.application.replies.thread_summary import (
        ThreadSummaryJob,
    )
    from khoailanggraph.modules.model_access import ModelClients
    from khoailanggraph.modules.projects import ProjectSnapshot
    from khoailanggraph.modules.runs import NewRun, Run, RunChoices
    from khoailanggraph.modules.runs.adapters import RunSettings
    from khoailanggraph.modules.usage.adapters import UsageSettings
    from khoailanggraph.modules.workflow import RunConfig
    from khoailanggraph.shared.kernel.aggregate_ids import RunId, ThreadId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True)
class ReplyProcess:
    """What a reply needs of the process that writes it: its settings, its clients, how it opens a
    session, and how it starts what follows. Each start takes the session that wrote the rows of
    what it starts, and may commit it."""

    settings: RunSettings
    usage: UsageSettings
    assistant: AssistantSettings
    clients: ModelClients
    open_session: Callable[[], AsyncSession]
    start_run: Callable[[AsyncSession, RunId], Awaitable[None]]
    start_reply: Callable[[AsyncSession, ReplyJob], Awaitable[None]]
    start_thread_summary: Callable[[AsyncSession, ThreadSummaryJob], Awaitable[None]]


def message_replies(process: ReplyProcess) -> MessageReplies:
    """The replies to the messages, written in the sessions that `process` opens."""

    @asynccontextmanager
    async def open_transaction() -> AsyncIterator[ReplyTransaction]:
        async with process.open_session() as session:
            yield SqlReplyTransaction(session, process)

    return MessageReplies(
        open_transaction,
        new_id=new_id,
        trace=_reply_trace,
        handed_over_errors=(LeaseLostError,),
    )


def _reply_trace(run: Run) -> AbstractContextManager[object]:
    return walk_trace(
        run_id=run.id,
        thread_id=run.thread_id,
        project_id=run.project_id,
        workflow_name=run.workflow_name,
    )


class SqlReplyRuns(ReplyRuns):
    """The runs that a reply reads and starts, over the async session of the reply."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def run_now(self, run_id: RunId, *, locked: bool = False) -> Run | None:
        """See the port."""

        def read(sync: Session) -> Run | None:
            runs = run_store(sync)
            return runs.locked(run_id) if locked else runs.current(run_id)

        return await self._session.run_sync(read)

    async def unfinished_run_of_thread(self, thread_id: ThreadId, workflow_name: str) -> Run | None:
        """See the port."""
        return await self._session.run_sync(
            lambda sync: run_store(sync).unfinished_of_thread(thread_id, workflow_name)
        )

    async def create_run(self, new_run: NewRun) -> Run:
        """See the port."""
        return await self._session.run_sync(lambda sync: run_store(sync).start(new_run))


class SqlReplyTransaction(ReplyTransaction):
    """The transaction of a reply, over one database session."""

    def __init__(self, session: AsyncSession, process: ReplyProcess) -> None:
        self._session = session
        self._process = process
        self._stores = ReplyStores(
            accounts=accounts_facade(session),
            projects=projects_facade(session),
            threads=threads_facade(session),
            messages=async_thread_message_store(session),
            recorder=reply_run_recording(session),
            runs=SqlReplyRuns(session),
        )

    @property
    def stores(self) -> ReplyStores:
        """See the port."""
        return self._stores

    async def commit(self) -> None:
        """See the port."""
        await self._session.commit()

    async def rollback(self) -> None:
        """See the port."""
        await self._session.rollback()

    async def resolve_config(
        self, project: ProjectSnapshot, user_id: UserId, choices: RunChoices
    ) -> RunConfig:
        """See the port."""
        resolver = run_config_resolver(self._session, self._process.settings)
        return await resolver.resolve(project, user_id, choices)

    async def decide(
        self, sent: SentMessage, config: RunConfig, watcher: Watcher
    ) -> AssistantOutcome:
        """See the port."""
        process = self._process
        asked = assistant_service.Asked(
            sent.project,
            sent.thread,
            sent.message.content,
            sent.message.sequence,
            sent.user_id,
            process.settings,
            process.usage,
            process.assistant,
            process.clients,
            config,
        )
        return await assistant_service.decide(self._session, asked, watcher)

    async def start_run(self, run_id: RunId) -> None:
        """See the port."""
        await self._process.start_run(self._session, run_id)

    async def start_reply(self, job: ReplyJob) -> None:
        """See the port."""
        await self._process.start_reply(self._session, job)

    async def start_thread_summary(self, job: ThreadSummaryJob) -> None:
        """See the port."""
        await self._process.start_thread_summary(self._session, job)
