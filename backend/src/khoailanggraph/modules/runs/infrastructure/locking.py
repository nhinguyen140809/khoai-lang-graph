"""Reading a run to change its status under the lock of its thread, so that a cancel, the answer to
a review and the walk of the run never write over each other."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.runs.models import RunRow

from khoailanggraph.features.runs import messages
from khoailanggraph.modules.threads.infrastructure.sequence import lock_thread
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session


def lock_run(session: Session, run_id: UUID) -> RunRow | None:
    """A run as it is now; nothing else starts, ends or resumes it until the transaction ends."""
    run = session.get(RunRow, run_id)
    if run is None:
        return None
    session.execute(lock_thread(run.thread_id))
    return session.get(RunRow, run_id, populate_existing=True)


async def lock_owned_run(session: AsyncSession, run_id: UUID) -> RunRow:
    """`lock_run` for a run that the route found the user owns; a run gone since responds 404."""
    run = await session.run_sync(lock_run, run_id)
    if run is None:
        raise not_found(messages.RUN_NOT_FOUND)
    return run
