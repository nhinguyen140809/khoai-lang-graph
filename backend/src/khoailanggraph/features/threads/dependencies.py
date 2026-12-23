"""The thread that a route names by its id, for the owner of its project only."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import Depends

from khoailanggraph.features.threads.models import ThreadRow
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode


@raises(ErrorCode.NOT_FOUND)
async def owned_thread(thread_id: UUID, user: CurrentUser, db: deps.DbSession) -> ThreadRow:
    """The thread of the path when the signed-in user owns its project; any other id answers 404."""
    # Imported here: the threads service reads the projects and the runs, which read the threads.
    from khoailanggraph.features.threads.service import get_thread_row  # noqa: PLC0415

    return await get_thread_row(db, thread_id, UUID(str(user.id)))


# `OwnedThread` for a route that reads the thread, `dependencies=[OwnsThread]` for one that only
# needs the check.
OwnedThread = Annotated[ThreadRow, Depends(owned_thread)]
OwnsThread = Depends(owned_thread)
