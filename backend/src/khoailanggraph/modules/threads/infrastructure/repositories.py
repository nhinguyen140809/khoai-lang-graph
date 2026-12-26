"""The repository of the threads over their table, in the transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.threads.domain.repositories import (
    ThreadReadRepository,
    ThreadWriteRepository,
)
from khoailanggraph.modules.threads.domain.thread import Thread, ThreadPage, ThreadStatus
from khoailanggraph.modules.threads.infrastructure.message_store import lock_thread
from khoailanggraph.modules.threads.infrastructure.tables import ThreadRow
from khoailanggraph.shared.database.paging import fetch_page
from khoailanggraph.shared.utc import assume_utc, assume_utc_or_none

if TYPE_CHECKING:
    from collections.abc import Collection

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.aggregate_ids import ProjectId, ThreadId


def _thread_of(row: ThreadRow) -> Thread:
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


def _write_changes(row: ThreadRow, thread: Thread) -> None:
    """Write the fields that the operations of the threads change. The stage and the time of the
    latest message are written by the runs, so a change of a thread never writes back a value of
    them that a run replaced meanwhile."""
    row.title = thread.title
    row.status = thread.status
    row.updated_at = thread.updated_at
    row.deleted_at = thread.deleted_at


class SqlThreadRepository(ThreadReadRepository, ThreadWriteRepository):
    """The threads in the `threads` table."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, thread_id: ThreadId) -> Thread | None:
        """The thread with this id, deleted or not; None when there is none."""
        row = await self._db.get(ThreadRow, thread_id)
        return None if row is None else _thread_of(row)

    async def page_of_projects(
        self, project_ids: Collection[ProjectId], *, cursor: int, limit: int
    ) -> ThreadPage:
        """The live threads of some projects, the latest message first, from the position
        `cursor`."""
        statement = (
            select(ThreadRow)
            .where(ThreadRow.project_id.in_(project_ids), ThreadRow.deleted_at.is_(None))
            .order_by(ThreadRow.last_message_at.desc(), ThreadRow.id)
        )
        rows, next_cursor = await fetch_page(self._db, statement, cursor=cursor, limit=limit)
        return ThreadPage(threads=[_thread_of(row) for row in rows], next_cursor=next_cursor)

    async def add(self, thread: Thread) -> None:
        """Keep a new thread."""
        row = ThreadRow(
            id=thread.id,
            project_id=thread.project_id,
            created_by=thread.created_by,
            current_stage=thread.current_stage,
            last_message_at=thread.last_message_at,
            created_at=thread.created_at,
        )
        _write_changes(row, thread)
        self._db.add(row)
        await self._db.flush()

    async def save(self, thread: Thread) -> None:
        """Keep the changes of a thread."""
        row = await self._db.get_one(ThreadRow, thread.id)
        _write_changes(row, thread)
        await self._db.flush()

    async def lock(self, thread_id: ThreadId) -> None:
        """Wait for the other transactions that number something in the thread or end a run of it,
        and keep new ones waiting until the transaction of the caller ends."""
        await self._db.execute(lock_thread(thread_id))
