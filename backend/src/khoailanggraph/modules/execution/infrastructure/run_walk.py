"""One walk of one run over its own database session: the rows it holds, the limits and the spending
it checks, and how far it got. The run, its steps and its calls of models all read and change it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.adapters import interrupt_store, run_event_log
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.artifacts.domain.change_set import ChangeSet
    from khoailanggraph.modules.execution.infrastructure.journal import RunJournal
    from khoailanggraph.modules.execution.infrastructure.tracing import WalkTrace
    from khoailanggraph.modules.model_access import Usage
    from khoailanggraph.modules.projects import ProjectSnapshot, SyncProjectsFacade
    from khoailanggraph.modules.runs import (
        ExecutionConfig,
        InterruptStore,
        Run,
        RunEventLog,
        RunStepStore,
        RunStore,
    )
    from khoailanggraph.modules.threads import ThreadMessage, ThreadMessageStore
    from khoailanggraph.modules.usage import SyncCostLedger
    from khoailanggraph.modules.workflow import REState, StepResult
    from khoailanggraph.shared.types.aggregate_ids import ThreadId
    from khoailanggraph.shared.types.errors import ErrorCode


@dataclass
class RunWalk:
    """What one walk of a run holds while it goes."""

    session: Session
    # The runs in the transaction of the walk; they keep the run as the walk read it.
    run_store: RunStore
    # The steps in the transaction of the walk.
    step_store: RunStepStore
    run: Run
    thread_id: ThreadId
    project: ProjectSnapshot
    projects: SyncProjectsFacade
    journal: RunJournal
    changes: ChangeSet
    trace: WalkTrace
    config: Mapping[str, object]
    limits: ExecutionConfig
    run_usage: Usage
    # The costs of the user, which each call of the walk adds to, and what they may spend in a
    # month.
    costs: SyncCostLedger
    month_budget: float | None
    results: list[StepResult] = field(default_factory=list)
    state: REState | None = None
    paused: bool = False
    failure: tuple[ErrorCode, str] | None = None
    # The messages that the intent router of the walk reads. The list is changed in place: the
    # context of the run holds it.
    pending_for_router: list[dict[str, str]] = field(default_factory=list)

    def reload_run(self) -> Run | None:
        """Keep what the walk changed of its run, then read the run as it is stored now, with what
        other transactions committed meanwhile, such as a cancel; None when the run is gone."""
        self.run_store.save(self.run)
        current = self.run_store.current(self.run.id)
        if current is not None:
            self.run = current
        return current

    @property
    def interrupts(self) -> InterruptStore:
        """The interrupts of the runs, in the transaction of the walk."""
        return interrupt_store(self.session)

    @property
    def events(self) -> RunEventLog:
        """The log of the run, in the transaction of the walk."""
        return run_event_log(self.session)

    @property
    def thread_messages(self) -> ThreadMessageStore:
        """The messages of the thread of the run, in the transaction of the walk."""
        return thread_message_store(self.session)

    def give_to_router(self, messages: list[ThreadMessage]) -> None:
        """The intent router of this walk reads `messages`, each of them."""
        self.pending_for_router[:] = [
            {"id": str(message.id), "content": message.content} for message in messages
        ]

    def fail(self, code: ErrorCode, message: str) -> None:
        """The run fails with this error when the walk ends."""
        self.failure = (code, message)

    def cancelled(self) -> bool:
        """Whether the run was cancelled meanwhile."""
        return self.run_store.status_now(self.run.id) == RunStatus.CANCELLED

    def pending_messages(self) -> list[ThreadMessage]:
        """The messages of the user that wait in the thread, in the order they were sent."""
        return self.thread_messages.reads.pending_messages(self.thread_id)

    def commit(self) -> None:
        """Commit what the walk wrote, with the run and its last event."""
        self.run.note_last_event(self.events.last_sequence(self.run.id), utcnow())
        self.run_store.save(self.run)
        self.session.commit()
