"""Thread use cases (§5): the conversation container, auto-created for a
project on first chat open, title nulled until the first message (§5)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID  # noqa: TC003 - FastAPI cast at runtime

from sqlalchemy import func, select

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.shared.types.run_status import RunStatus

from khoailanggraph.agents import workflows
from khoailanggraph.domain.statuses import UNFINISHED_RUN_STATUSES, ThreadStatus
from khoailanggraph.features.runs.models import RunRow
from khoailanggraph.features.threads import messages, schemas
from khoailanggraph.features.threads.models import ThreadRow
from khoailanggraph.features.threads.sequence import lock_thread
from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.paging import fetch_page
from khoailanggraph.shared.types.errors import (
    FieldProblem,
    fields_invalid,
    invalid_state,
    not_found,
)


async def latest_run_status(session: AsyncSession, thread_id: UUID) -> RunStatus | None:
    """The status of the latest run of a thread, unfinished or ended; null before its first run."""
    return await session.scalar(
        select(RunRow.status)
        .where(
            RunRow.thread_id == thread_id,
            RunRow.workflow_name == workflows.MAIN_WORKFLOW.name,
        )
        .order_by(RunRow.number.desc())
        .limit(1)
    )


async def active_run_of_thread(session: AsyncSession, thread_id: UUID) -> str | None:
    """The run of the main workflow that is queued, running or waiting for a review, if there is
    one: it comes from the runs of the thread, which hold at most one of each workflow."""
    found = await session.scalar(
        select(RunRow.id)
        .where(
            RunRow.thread_id == thread_id,
            RunRow.workflow_name == workflows.MAIN_WORKFLOW.name,
            RunRow.status.in_(UNFINISHED_RUN_STATUSES),
        )
        .limit(1)
    )
    return str(found) if found is not None else None


async def thread_view(session: AsyncSession, row: ThreadRow) -> schemas.ThreadSummary:
    """The thread shape the client reads, with the status of its latest run."""
    return schemas.ThreadSummary(
        id=str(row.id),
        project_id=str(row.project_id),
        created_by=str(row.created_by),
        title=row.title,
        status=row.status,
        current_stage=row.current_stage,
        active_run_id=await active_run_of_thread(session, row.id),
        latest_run_status=await latest_run_status(session, row.id),
        last_message_at=row.last_message_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


async def get_thread_row(session: AsyncSession, thread_id: UUID, owner_id: UUID) -> ThreadRow:
    """The thread row of this owner; a thread of another user answers like a missing one."""
    row = await session.get(ThreadRow, thread_id)
    if row is None or row.deleted_at is not None:
        raise not_found(messages.THREAD_NOT_FOUND)
    if not await projects_facade(session).is_open_to(row.project_id, owner_id):
        raise not_found(messages.THREAD_NOT_FOUND)
    return row


async def list_threads(
    session: AsyncSession,
    *,
    project_id: UUID,
    owner_id: UUID,
    cursor: int,
    limit: int,
) -> tuple[list[schemas.ThreadSummary], int | None]:
    """The threads of a project, newest message first (API.md §5)."""
    await projects_facade(session).open_project(project_id, owner_id)
    statement = (
        select(ThreadRow)
        .where(
            ThreadRow.project_id == project_id,
            ThreadRow.deleted_at.is_(None),
        )
        .order_by(ThreadRow.last_message_at.desc(), ThreadRow.id)
    )
    rows, next_cursor = await fetch_page(session, statement, cursor=cursor, limit=limit)
    return [await thread_view(session, row) for row in rows], next_cursor


async def create_thread(
    session: AsyncSession,
    *,
    project_id: UUID,
    owner_id: UUID,
    created_by: UUID,
    title: str | None = None,
) -> ThreadRow:
    """The empty conversation the first message later fills (§5)."""
    await projects_facade(session).open_project(project_id, owner_id)
    row = ThreadRow(
        project_id=project_id,
        created_by=created_by,
        title=title,
        last_message_at=utcnow(),
    )
    session.add(row)
    await session.flush()
    return row


async def list_user_threads(
    session: AsyncSession,
    *,
    owner_id: UUID,
    project_id: UUID | None,
    cursor: int,
    limit: int,
) -> tuple[list[schemas.ThreadSummary], int | None]:
    """The threads of the user across their projects, or of one project, newest message first."""
    project_ids = await projects_facade(session).ids_open_to(owner_id)
    statement = select(ThreadRow).where(
        ThreadRow.project_id.in_(project_ids), ThreadRow.deleted_at.is_(None)
    )
    if project_id is not None:
        statement = statement.where(ThreadRow.project_id == project_id)
    statement = statement.order_by(ThreadRow.last_message_at.desc(), ThreadRow.id)
    rows, next_cursor = await fetch_page(session, statement, cursor=cursor, limit=limit)
    return [await thread_view(session, row) for row in rows], next_cursor


async def update_thread(
    session: AsyncSession, row: ThreadRow, body: schemas.ThreadPatch
) -> ThreadRow:
    """Change the title or the status of a thread. The title is a text with more than
    whitespace and cannot be set back to null."""
    given = body.model_fields_set
    problems: list[FieldProblem] = []
    if "title" in given and (body.title is None or not body.title.strip()):  # noqa: PLR2004 - older than the rule
        problems.append({"field": "title", "message": "Enter a title."})
    if "status" in given and body.status is None:  # noqa: PLR2004 - older than the rule
        problems.append({"field": "status", "message": "Choose active or archived."})
    if problems:
        raise fields_invalid(problems)
    if "title" in given and body.title is not None:  # noqa: PLR2004 - older than the rule
        row.title = body.title.strip()
    if "status" in given and body.status is not None:  # noqa: PLR2004 - older than the rule
        row.status = ThreadStatus(body.status)
    row.updated_at = utcnow()
    await session.flush()
    return row


async def has_unfinished_thread_run(session: AsyncSession, thread_id: UUID) -> bool:
    """Whether a run of the thread is queued, running or waiting for a review."""
    count = await session.scalar(
        select(func.count()).where(
            RunRow.thread_id == thread_id, RunRow.status.in_(UNFINISHED_RUN_STATUSES)
        )
    )
    return bool(count)


async def delete_thread(session: AsyncSession, row: ThreadRow) -> None:
    """Soft delete a thread; one with an unfinished run is refused: the run is stopped first. The
    lock of the thread is taken first, so that a message that starts a run of the thread
    meanwhile either ends before the check or waits until the thread is deleted."""
    await session.execute(lock_thread(row.id))
    if await has_unfinished_thread_run(session, row.id):
        raise invalid_state(messages.THREAD_RUN_UNFINISHED)
    row.deleted_at = utcnow()
    await session.flush()
