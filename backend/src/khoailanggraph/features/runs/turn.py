"""Reading a run to change its status: in the turn of its thread, so that a cancel, the answer to a
review and the walk of the run never write over each other."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.features.runs import service
from khoailanggraph.features.runs.messages import RUN_NOT_FOUND
from khoailanggraph.features.runs.models import RunRow
from khoailanggraph.features.threads import thread_turn
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session


def run_in_turn(session: Session, run_id: UUID) -> RunRow | None:
    """A run as it is now; nothing else starts, ends or resumes it until the transaction ends."""
    run = session.get(RunRow, run_id)
    if run is None:
        return None
    session.execute(thread_turn(run.thread_id))
    return session.get(RunRow, run_id, populate_existing=True)


async def own_run_in_turn(session: AsyncSession, run_id: UUID, user_id: UUID) -> RunRow:
    """`run_in_turn` for a run of this user; another user's run answers like a missing one."""
    await service.get_run_row(session, run_id, user_id)
    run = await session.run_sync(run_in_turn, run_id)
    if run is None:
        raise not_found(RUN_NOT_FOUND)
    return run
