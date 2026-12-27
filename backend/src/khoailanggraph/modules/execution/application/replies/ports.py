"""What the reply of the assistant to a message needs from outside: the runs it reads and starts,
the stores it writes, and the transaction that it reads, writes and starts what follows in."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from khoailanggraph.modules.accounts import AccountsFacade
    from khoailanggraph.modules.assistant import AssistantOutcome, Watcher
    from khoailanggraph.modules.execution.application.replies.reply_job import (
        ReplyJob,
        SentMessage,
    )
    from khoailanggraph.modules.execution.application.replies.reply_recording import (
        ReplyRunRecording,
    )
    from khoailanggraph.modules.execution.application.replies.thread_summary import (
        ThreadSummaryJob,
    )
    from khoailanggraph.modules.projects import ProjectsFacade, ProjectSnapshot
    from khoailanggraph.modules.runs import NewRun, Run, RunChoices
    from khoailanggraph.modules.threads import AsyncThreadMessageStore, ThreadsFacade
    from khoailanggraph.modules.workflow import RunConfig
    from khoailanggraph.shared.kernel.aggregate_ids import RunId, ThreadId
    from khoailanggraph.shared.types.user_id import UserId


class ReplyRuns(Protocol):
    """The runs that a reply reads, and the runs of the main workflow that it starts."""

    async def run_now(self, run_id: RunId, *, locked: bool = False) -> Run | None:
        """The run as it is stored now; with `locked`, under the lock of its thread."""
        ...

    async def unfinished_run_of_thread(self, thread_id: ThreadId, workflow_name: str) -> Run | None:
        """The run of the workflow in the thread that has not finished; None when there is none."""
        ...

    async def create_run(self, new_run: NewRun) -> Run:
        """Store a new queued run; raises `UnfinishedRunExistsError` when another request started
        the run of the thread first."""
        ...


@dataclass(frozen=True)
class ReplyStores:
    """The stores that a reply reads and writes, all in its one transaction."""

    # The accounts, to know whether the sender still exists.
    accounts: AccountsFacade
    projects: ProjectsFacade
    threads: ThreadsFacade
    messages: AsyncThreadMessageStore
    # The run of a reply of the assistant.
    recorder: ReplyRunRecording
    runs: ReplyRuns


class ReplyTransaction(Protocol):
    """The one transaction that the reply to a message reads and writes in, with the assistant that
    decides and the starts of what follows the reply. Both starts write the rows of what they start
    in this transaction, and may commit it."""

    @property
    def stores(self) -> ReplyStores:
        """The stores that the reply reads and writes in this transaction."""
        ...

    async def commit(self) -> None:
        """Commit what the reply wrote until now."""
        ...

    async def rollback(self) -> None:
        """Take back what the reply wrote since the last commit."""
        ...

    async def resolve_config(
        self, project: ProjectSnapshot, user_id: UserId, choices: RunChoices
    ) -> RunConfig:
        """The configuration of a run that starts now, from the choices down to the defaults."""
        ...

    async def decide(
        self, sent: SentMessage, config: RunConfig, watcher: Watcher
    ) -> AssistantOutcome:
        """Ask the assistant what the message is, and its reply when it is about the application."""
        ...

    async def start_run(self, run_id: RunId) -> None:
        """Start the walk of a run of the main workflow that this transaction wrote."""
        ...

    async def start_reply(self, job: ReplyJob) -> None:
        """Start the reply to a message that waited, whose run this transaction wrote."""
        ...

    async def start_thread_summary(self, job: ThreadSummaryJob) -> None:
        """Start bringing the summary of a thread up to date, after the reply that this
        transaction wrote."""
        ...
