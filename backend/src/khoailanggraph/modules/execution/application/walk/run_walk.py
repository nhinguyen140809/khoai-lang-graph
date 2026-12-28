"""One walk of one run in its own transaction: the stores it writes through, the limits and the
spending it checks, and how far it got. The run, its steps and its calls of models all read and
change it."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs import takes_waiting_message
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.execution.application.walk.ports import (
        RunJournal,
        StepResultStore,
        WalkTrace,
        WalkTransaction,
    )
    from khoailanggraph.modules.projects import ProjectSnapshot, SyncProjectsFacade
    from khoailanggraph.modules.runs import (
        ExecutionConfig,
        InterruptStore,
        MemorySummaryStore,
        Run,
        RunEventLog,
        RunStepStore,
        RunStore,
    )
    from khoailanggraph.modules.threads import ThreadMessage, ThreadMessageStore
    from khoailanggraph.modules.usage import SyncCostLedger, UsageTotals
    from khoailanggraph.modules.workflow import REState, StepResult
    from khoailanggraph.shared.ids.id_source import IdSource
    from khoailanggraph.shared.kernel.aggregate_ids import ThreadId
    from khoailanggraph.shared.time.clock import Clock, MonotonicClock
    from khoailanggraph.shared.types.errors import ErrorCode


@dataclass
class RunWalk:
    """What one walk of a run holds while it goes."""

    transaction: WalkTransaction
    # The runs in the transaction of the walk; they keep the run as the walk read it.
    run_store: RunStore
    # The steps in the transaction of the walk.
    step_store: RunStepStore
    run: Run
    thread_id: ThreadId
    project: ProjectSnapshot
    projects: SyncProjectsFacade
    journal: RunJournal
    # The interrupts, the log of the run and the messages of its thread, in the transaction of the
    # walk.
    interrupts: InterruptStore
    events: RunEventLog
    thread_messages: ThreadMessageStore
    # Where the results of a step that succeeded are kept.
    result_store: StepResultStore
    # The summaries of the conversations that the steps read, in the transaction of the walk.
    memory_summaries: MemorySummaryStore
    # A new change set over the project as the saved changes leave it: one for each step, and one
    # for what the walk changes outside a step, such as an approval at a review.
    open_changes: Callable[[], ChangeSet]
    trace: WalkTrace
    config: Mapping[str, object]
    limits: ExecutionConfig
    run_usage: UsageTotals
    # The costs of the user, which each call of the walk adds to, and what they may spend in a
    # month.
    costs: SyncCostLedger
    month_budget: float | None
    # Where the walk reads the time from, and takes the ids of its steps and runs from.
    clock: Clock
    new_id: IdSource
    # Where the walk reads how long a step or a group of text takes.
    monotonic_clock: MonotonicClock
    results: list[StepResult] = field(default_factory=list)
    state: REState | None = None
    paused: bool = False
    failure: tuple[ErrorCode, str] | None = None
    # The messages that the intent router of the walk reads. The list is changed in place: the
    # context of the run holds it.
    pending_for_router: list[dict[str, str]] = field(default_factory=list)
    # Held by each write through the transaction of the walk from a call of a tool or a model: the
    # calls of one turn run in threads of their own, and the session lets one thread at a time use
    # it, while their searches and model calls still run at the same time.
    session_lock: threading.RLock = field(default_factory=threading.RLock)

    def reload_run(self) -> Run | None:
        """Keep what the walk changed of its run, then read the run as it is stored now, with what
        other transactions committed meanwhile, such as a cancel; None when the run is gone."""
        self.run_store.save(self.run)
        current = self.run_store.current(self.run.id)
        if current is not None:
            self.run = current
        return current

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
        """The messages of the user that wait in the thread and that this run takes, in the order
        they were sent."""
        return [
            message
            for message in self.thread_messages.reads.pending_messages(self.thread_id)
            if takes_waiting_message(
                self.run.id,
                message.run_id,
                None if message.run_id is None else self.run_store.status_now(message.run_id),
            )
        ]

    def add_notes(self, notes: Sequence[Mapping[str, str]]) -> None:
        """The notes of the running step, which a tool that ran in a thread of its own may send."""
        with self.session_lock:
            self.journal.add_notes(notes)

    def commit(self) -> None:
        """Commit what the walk wrote, with the run and its last event."""
        with self.session_lock:
            self.run.note_last_event(self.events.last_sequence(self.run.id), self.clock())
            self.run_store.save(self.run)
            self.transaction.commit()
