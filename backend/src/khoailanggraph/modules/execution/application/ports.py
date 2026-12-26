"""What the walk of a run needs from outside: the transaction it commits, the journal that tells of
its work, the trace of its steps, the stores that keep what a step produced, and the rewind of a
run to before one of its steps. And what the reply of the assistant to a message needs: the
transaction that it reads, writes and starts what follows in."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from uuid import UUID

    from khoailanggraph.modules.accounts import AccountsFacade
    from khoailanggraph.modules.artifacts.domain.change_set import ChangeSet
    from khoailanggraph.modules.assistant import AssistantOutcome, Watcher
    from khoailanggraph.modules.execution.application.reply_job import (
        ReplyJob,
        SentMessage,
    )
    from khoailanggraph.modules.execution.application.reply_recording import ReplyRunRecording
    from khoailanggraph.modules.projects import ProjectsFacade, ProjectSnapshot
    from khoailanggraph.modules.runs import NewRun, Run, RunChoices, RunStep
    from khoailanggraph.modules.threads import AsyncThreadMessageStore, ThreadsFacade
    from khoailanggraph.modules.workflow import ItemRef, RunConfig, StepResult
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId, ThreadId
    from khoailanggraph.shared.kernel.run_event_type import RunEventType
    from khoailanggraph.shared.types.user_id import UserId


class WalkTransaction(Protocol):
    """The one transaction of a walk, which every store of the walk writes in."""

    def commit(self) -> None:
        """Commit what the walk wrote until now."""
        ...


class RunJournal(Protocol):
    """What a run tells of its work: its events, and the notes of its steps."""

    # The step of the run that is writing; None between two steps.
    step: RunStep | None
    # The user whose decision the writes follow, such as an approval at a review; None when the
    # writes follow no decision.
    user_id: UserId | None

    @property
    def step_id(self) -> UUID | None:
        """The step of the run that is writing; None between two steps."""
        ...

    def begin_node(self, step: RunStep, agent_role: AgentRole | None) -> None:
        """A node starts in a step: its writes are credited to the step and to its role."""
        ...

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """The notes of the running step, kept with it and sent as they are written."""
        ...

    def tell(self, event: RunEventType, data: dict[str, object]) -> None:
        """Add an event of the running step."""
        ...

    def emit(
        self, event_type: RunEventType, data: dict[str, object], *, step_id: UUID | None = None
    ) -> int:
        """Add an event of a step, or without one of the whole run, and return its sequence."""
        ...

    def produced(self) -> list[ItemRef]:
        """The items that the node wrote since it began."""
        ...


class WalkTrace(Protocol):
    """The trace of one walk of a run, one span for each of its steps."""

    def begin_step(self, step: RunStep) -> None:
        """A step starts; the calls it makes are inside its span."""
        ...

    def end_step(self, error: str | None = None) -> None:
        """The step ended, with the error it failed with if any."""
        ...


class StepResultStore(Protocol):
    """Where the results of a step that succeeded are kept."""

    def save(self, results: Sequence[StepResult]) -> None:
        """Save what the step wrote, post its reports, and record that it received its
        directives, so that no later step of its node receives them as new."""
        ...


class ChangeSetStore(Protocol):
    """Where the changes that a walk makes outside a step, such as an approval at a review, are
    saved."""

    def save(self, changes: ChangeSet) -> None:
        """Save the changes, credited as the journal of the walk says."""
        ...


class RunRewind(Protocol):
    """The undo of what a run did from one of its steps on."""

    def bring_back_before(
        self, step: RunStep, project_id: ProjectId, by_user: UserId | None = None
    ) -> None:
        """Set the documents of the project back to how they were before `step` ran: as the user
        `by_user` asked, or without one as the agent of the step that is undone."""
        ...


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
