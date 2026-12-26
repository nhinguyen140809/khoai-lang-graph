"""Which projects a user may open."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.projects.domain.project import Project
    from khoailanggraph.modules.projects.domain.repositories import ProjectRepository
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.user_id import UserId


class ProjectAccess:
    """Finds a project for a user who may open it."""

    def __init__(self, projects: ProjectRepository) -> None:
        self._projects = projects

    async def open_project(self, project_id: ProjectId, user_id: UserId) -> Project:
        """The project, when the user owns it and it is not deleted. Any other project raises
        `not_found` like a missing one, so an id cannot tell that a project of another user
        exists."""
        project = await self._projects.by_id(project_id)
        if project is None or not project.is_open_to(user_id):
            raise not_found(messages.PROJECT_NOT_FOUND)
        return project

    async def is_open_to(self, project_id: ProjectId, user_id: UserId) -> bool:
        """Whether the user owns the project and it is not deleted; false for a missing one."""
        project = await self._projects.by_id(project_id)
        return project is not None and project.is_open_to(user_id)

    async def ids_open_to(self, user_id: UserId) -> Sequence[ProjectId]:
        """The ids of the projects that the user may open."""
        return await self._projects.ids_of_owner(user_id)

    async def project_of_any_owner(self, project_id: ProjectId) -> Project | None:
        """The project with this id, whoever owns it, for a caller that checked the user through
        something of the project; None when it is missing or deleted. It never checks the owner:
        a request of a user opens a project with `open_project`."""
        project = await self._projects.by_id(project_id)
        return None if project is None else project.unless_deleted()
