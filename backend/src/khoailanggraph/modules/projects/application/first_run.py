"""What the first run of a project leaves on the project: the message that started it, and a
name taken from the idea of the user when the project has none."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.projects.domain.project import Project
    from khoailanggraph.modules.projects.domain.repositories import (
        ProjectRepository,
        SyncProjectRepository,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


class InitialMessages:
    """Keeps the message that started the first run of a project."""

    def __init__(self, projects: ProjectRepository) -> None:
        self._projects = projects

    async def record_initial_message(self, project_id: ProjectId, message_id: UUID) -> None:
        """Keep the message on its project, unless the project has one or is missing."""
        project = await self._projects.by_id(project_id)
        if project is not None and project.record_initial_message(message_id):
            await self._projects.save(project)


class FirstRunNaming:
    """Reads the project of a run and names it after the idea of its first run, for a run that
    walks its steps without awaiting."""

    def __init__(self, projects: SyncProjectRepository) -> None:
        self._projects = projects

    def project_of_any_owner(self, project_id: ProjectId) -> Project | None:
        """The project with this id, whoever owns it; None when it is missing or deleted."""
        project = self._projects.by_id(project_id)
        return None if project is None else project.unless_deleted()

    def name_from_idea(self, project_id: ProjectId, idea: str) -> str | None:
        """Name the project after the idea, when it has no name. The name given, or None."""
        project = self._projects.by_id(project_id)
        name = None if project is None else project.name_from_idea(idea)
        if project is not None and name is not None:
            self._projects.save(project)
        return name
