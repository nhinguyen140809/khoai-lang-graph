"""What the thread routes take from their request: the operations of the threads over the database
session of the request, and the thread that a route names by its id."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.threads.application.facade import ThreadSnapshot
from khoailanggraph.modules.threads.application.thread_access import ThreadAccess
from khoailanggraph.modules.threads.application.thread_summaries import ThreadSummaries
from khoailanggraph.modules.threads.application.threads import Threads
from khoailanggraph.modules.threads.domain.thread import Thread
from khoailanggraph.modules.threads.infrastructure.repositories import SqlThreadRepository
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.state.app_state import AppKey, state_of
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.aggregate_ids import ThreadId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.threads.application.ports import (
        ThreadRunOverview,
        UnfinishedThreadRuns,
    )
    from khoailanggraph.shared.database.session_types import AsyncSession


@dataclass(frozen=True, slots=True, kw_only=True)
class ThreadPorts:
    """The ports of the threads that the composition root fills: the runs of a thread, each built
    over the database session of a request."""

    run_overview: Callable[[AsyncSession], ThreadRunOverview]
    unfinished_runs: Callable[[AsyncSession], UnfinishedThreadRuns]


THREAD_PORTS: AppKey[ThreadPorts] = AppKey("thread_ports")


def user_threads(request: Request, db: deps.DbSession) -> Threads:
    """Creating, changing and deleting the threads of the users."""
    projects = projects_facade(db)
    return Threads(
        SqlThreadRepository(db),
        ensure_project_open=projects.open_project,
        runs=state_of(request.app, THREAD_PORTS).unfinished_runs(db),
        clock=utcnow,
        new_id=new_id,
    )


def thread_summaries(request: Request, db: deps.DbSession) -> ThreadSummaries:
    """The threads of the users, each with what its runs show."""
    projects = projects_facade(db)
    return ThreadSummaries(
        SqlThreadRepository(db),
        ensure_project_open=projects.open_project,
        accessible_project_ids=projects.ids_open_to,
        runs=state_of(request.app, THREAD_PORTS).run_overview(db),
    )


@raises(ErrorCode.NOT_FOUND)
async def owned_thread(thread_id: ThreadId, user: CurrentUser, db: deps.DbSession) -> Thread:
    """The thread of the path when the signed-in user may open its project; any other id answers
    404."""
    access = ThreadAccess(SqlThreadRepository(db), projects_facade(db).is_open_to)
    return await access.open_thread(thread_id, user.id)


UserThreads = Annotated[Threads, Depends(user_threads)]
UserThreadSummaries = Annotated[ThreadSummaries, Depends(thread_summaries)]
# A route of the threads that reads or changes the thread takes `OwnedThread`; a route of another
# module that reads it takes `OwnedThreadSnapshot`, and one that only needs the check is marked
# `dependencies=[OwnsThread]`. The request looks the thread up once for all of them.
OwnedThread = Annotated[Thread, Depends(owned_thread)]
OwnsThread = Depends(owned_thread)


def owned_thread_snapshot(thread: OwnedThread) -> ThreadSnapshot:
    """The thread of the path, as another module reads it."""
    return ThreadSnapshot.of(thread)


OwnedThreadSnapshot = Annotated[ThreadSnapshot, Depends(owned_thread_snapshot)]
