"""What the operations of the threads need from outside the module, besides the repository, the
clock and the ids of the shared types: which projects a user may open, and the runs of a thread."""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.shared.types.aggregate_ids import ProjectId, RunId, ThreadId

if TYPE_CHECKING:
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.run_status import RunStatus

# The check of whether a user, the second argument, may open a project, the first one.
type ProjectAccessCheck = Callable[[ProjectId, UserId], Awaitable[bool]]
# The guard that raises `not_found` unless a user, the second argument, may open a project, the
# first one.
type ProjectAccessGuard = Callable[[ProjectId, UserId], Awaitable[object]]
# The query for the ids of the projects that a user may open.
type AccessibleProjectIds = Callable[[UserId], Awaitable[Sequence[ProjectId]]]


class ThreadRunOverview(Protocol):
    """The runs of the main workflow of some threads, as a list of threads shows them; each read
    takes the threads together, so a page of threads costs one query per read."""

    async def active_run_ids(self, thread_ids: Collection[ThreadId]) -> Mapping[ThreadId, RunId]:
        """The run of each thread that is queued, running or waiting for a review; a thread
        without one is missing."""
        ...

    async def latest_run_statuses(
        self, thread_ids: Collection[ThreadId]
    ) -> Mapping[ThreadId, RunStatus]:
        """The status of the latest run of each thread, finished or not; a thread before its
        first run is missing."""
        ...


class UnfinishedThreadRuns(Protocol):
    """Whether a thread has a run that is not finished."""

    async def has_unfinished_run(self, thread_id: ThreadId) -> bool:
        """Whether a run of the thread, of any workflow, is queued, running or waiting for a
        review."""
        ...
