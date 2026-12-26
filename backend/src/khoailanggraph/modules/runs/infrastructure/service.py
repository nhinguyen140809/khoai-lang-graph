"""The rules around the runs of a thread: one unfinished run of a workflow at a time, the next
number of a new run, and the messages that a run left undelivered.

`role_models` is the seam that a test or a script replaces to run the workflow offline; other
modules read it through `run_role_models`, which looks it up at call time.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import func, select

from khoailanggraph.modules.runs.domain.run import UNFINISHED_RUN_STATUSES
from khoailanggraph.modules.runs.infrastructure.tables import (
    RunRow,
)
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.shared.database.numbering import insert_numbered

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ThreadId
    from khoailanggraph.shared.types.model_id import ModelId


def role_models() -> dict[AgentRole, ModelId]:
    """The per-role model map of a run: empty: each role resolves through
    `config/models.yaml` (defaults/roles) against the gateway env keys."""
    return {}


def run_role_models() -> dict[AgentRole, ModelId]:
    """The per-role model map of a run as `role_models` gives it when called, replaced or not."""
    return role_models()


def unfinished_run(thread_id: ThreadId, workflow_name: str) -> Select[RunRow]:
    """The run of a workflow in the thread that is queued, running or waiting for a review, if
    there is one: a thread has at most one for each workflow."""
    return (
        select(RunRow)
        .where(
            RunRow.thread_id == thread_id,
            RunRow.workflow_name == workflow_name,
            RunRow.status.in_(UNFINISHED_RUN_STATUSES),
        )
        .order_by(RunRow.number.desc())
        .limit(1)
    )


class RunConflictError(Exception):
    """A run of the workflow is already unfinished in the thread, which another request started
    between the moment this one looked and the moment it wrote."""

    def __init__(self, existing: RunRow) -> None:
        super().__init__("the thread has an unfinished run of this workflow")
        self.existing = existing


async def create_run(
    session: AsyncSession, thread_id: ThreadId, build: Callable[[int], RunRow]
) -> RunRow:
    """Write a new run of a thread, with the next number, whatever other requests do meanwhile.

    The database refuses a second unfinished run of a workflow in a thread, and a number used twice.
    When another request wrote an unfinished run of the same workflow first, `RunConflictError`
    carries it, so that the caller can wait for that run. When another request took the number, the
    run is written again with the next one. `build` makes the run for a number, for each attempt.
    """
    return await session.run_sync(create_run_sync, thread_id, build)


def create_run_sync(
    session: Session, thread_id: ThreadId, build: Callable[[int], RunRow]
) -> RunRow:
    """`create_run` for the code that writes through a synchronous session, such as a run."""

    def refuse_second_unfinished(run: RunRow) -> None:
        if run.status in UNFINISHED_RUN_STATUSES:
            existing = session.scalar(unfinished_run(thread_id, run.workflow_name))
            if existing is not None:
                raise RunConflictError(existing)

    thread_message_store(session).writes.lock_thread(thread_id)
    last_number = select(func.max(RunRow.number)).where(RunRow.thread_id == thread_id)
    return insert_numbered(
        session, last_number, build, what="run", on_refused=refuse_second_unfinished
    )
