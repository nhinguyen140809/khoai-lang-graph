"""Reading a run to change its status under the lock of its thread, so that a cancel, the answer to
a review and the walk of the run never write over each other."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.modules.threads.adapters import thread_message_store

if TYPE_CHECKING:
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.aggregate_ids import RunId


def lock_run(session: Session, run_id: RunId) -> RunRow | None:
    """A run as it is now; nothing else starts, ends or resumes it until the transaction ends."""
    run = session.get(RunRow, run_id)
    if run is None:
        return None
    thread_message_store(session).writes.lock_thread(run.thread_id)
    return session.get(RunRow, run_id, populate_existing=True)
