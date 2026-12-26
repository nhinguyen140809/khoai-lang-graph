"""The thread of a row of the table of the threads."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.threads.domain.thread import Thread, ThreadStatus
from khoailanggraph.shared.time.utc import assume_utc, assume_utc_or_none

if TYPE_CHECKING:
    from khoailanggraph.modules.threads.infrastructure.tables import ThreadRow


def thread_of(row: ThreadRow) -> Thread:
    """The thread of a row of the table of the threads."""
    return Thread(
        id=row.id,
        project_id=row.project_id,
        created_by=row.created_by,
        title=row.title,
        status=ThreadStatus(row.status),
        current_stage=row.current_stage,
        last_message_at=assume_utc(row.last_message_at),
        created_at=assume_utc(row.created_at),
        updated_at=assume_utc(row.updated_at),
        deleted_at=assume_utc_or_none(row.deleted_at),
    )
