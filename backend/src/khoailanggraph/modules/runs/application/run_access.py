"""Finding a run that a user may open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from khoailanggraph.modules.runs.application.ports import ProjectAccessCheck
    from khoailanggraph.modules.runs.domain.repositories import RunRepository
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.types.user_id import UserId


# Part of RunService.
class RunAccess:
    """The runs of the projects that a user may open; any other run reads like a missing one."""

    def __init__(self, runs: RunRepository, *, can_open_project: ProjectAccessCheck) -> None:
        self._runs = runs
        self._can_open_project = can_open_project

    async def open_run(self, run_id: RunId, user_id: UserId) -> Run:
        """The run, when the user may open its project; `not_found` otherwise."""
        run = await self._runs.by_id(run_id)
        if run is None or not await self._can_open_project(run.project_id, user_id):
            raise not_found(messages.RUN_NOT_FOUND)
        return run
