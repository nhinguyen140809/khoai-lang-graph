"""One walk of one run over its own database session: the rows it holds, the limits and the spending
it checks, and how far it got. The run, its steps and its calls of models all read and change it."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.runs.infrastructure.tables import RunEventRow
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow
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
    from khoailanggraph.modules.runs import ExecutionConfig
    from khoailanggraph.modules.runs.infrastructure.tables import RunRow
    from khoailanggraph.modules.threads.infrastructure.tables import ThreadRow
    from khoailanggraph.modules.workflow import REState, StepResult
    from khoailanggraph.shared.types.errors import ErrorCode


@dataclass
class RunWalk:
    """What one walk of a run holds while it goes."""

    session: Session
    run: RunRow
    thread: ThreadRow
    project: ProjectSnapshot
    projects: SyncProjectsFacade
    journal: RunJournal
    changes: ChangeSet
    trace: WalkTrace
    config: Mapping[str, object]
    limits: ExecutionConfig
    run_usage: Usage
    # What the user spent this month in other runs, and what they may spend.
    month_before: float
    month_budget: float | None
    results: list[StepResult] = field(default_factory=list)
    state: REState | None = None
    paused: bool = False
    failure: tuple[ErrorCode, str] | None = None
    # The messages that the intent router of the walk reads. The list is changed in place: the
    # context of the run holds it.
    pending_for_router: list[dict[str, str]] = field(default_factory=list)

    def give_to_router(self, messages: list[MessageRow]) -> None:
        """The intent router of this walk reads `messages`, each of them."""
        self.pending_for_router[:] = [
            {"id": str(message.id), "content": message.content} for message in messages
        ]

    def fail(self, code: ErrorCode, message: str) -> None:
        """The run fails with this error when the walk ends."""
        self.failure = (code, message)

    def cancelled(self) -> bool:
        """Whether the run was cancelled meanwhile."""
        self.session.refresh(self.run, attribute_names=["status"])
        return self.run.status == RunStatus.CANCELLED

    def pending_messages(self) -> list[MessageRow]:
        """The messages of the user that wait in the thread, in the order they were sent."""
        return list(
            self.session.scalars(
                select(MessageRow)
                .where(
                    MessageRow.thread_id == self.thread.id,
                    MessageRow.author == MessageAuthor.USER,
                    MessageRow.delivery == MessageDelivery.PENDING,
                )
                .order_by(MessageRow.sequence)
            ).all()
        )

    def commit(self) -> None:
        """Commit what the walk wrote, with the last event of the run noted on its row."""
        top = self.session.scalar(
            select(func.max(RunEventRow.sequence)).where(RunEventRow.run_id == self.run.id)
        )
        self.run.last_event_id = int(top or 0)
        self.run.updated_at = utcnow()
        self.session.commit()
