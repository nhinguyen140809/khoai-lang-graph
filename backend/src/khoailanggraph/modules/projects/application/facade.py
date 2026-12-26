"""What other modules may ask of the projects. Every operation delegates to a use case, and a
project leaves as a `ProjectSnapshot`, so that no other module can change it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.application.project_snapshot import ProjectSnapshot

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from khoailanggraph.modules.projects.application.first_run import (
        FirstRunNaming,
        InitialMessages,
    )
    from khoailanggraph.modules.projects.application.project_access import ProjectAccess
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.user_id import UserId


class ProjectsFacade:
    """The public API of the projects: which projects a user may open, and the message that
    started the first run of a project."""

    def __init__(self, access: ProjectAccess, initial_messages: InitialMessages) -> None:
        self._access = access
        self._initial_messages = initial_messages

    async def open_project(self, project_id: ProjectId, user_id: UserId) -> ProjectSnapshot:
        """The project, when the user owns it and it is not deleted; `not_found` otherwise."""
        return ProjectSnapshot.of(await self._access.open_project(project_id, user_id))

    async def is_open_to(self, project_id: ProjectId, user_id: UserId) -> bool:
        """Whether the user owns the project and it is not deleted."""
        return await self._access.is_open_to(project_id, user_id)

    async def ids_open_to(self, user_id: UserId) -> Sequence[ProjectId]:
        """The ids of the projects that the user may open."""
        return await self._access.ids_open_to(user_id)

    async def project_of_any_owner(self, project_id: ProjectId) -> ProjectSnapshot | None:
        """The project, whoever owns it, for a caller that checked the user through something of
        the project; None when it is missing or deleted."""
        project = await self._access.project_of_any_owner(project_id)
        return None if project is None else ProjectSnapshot.of(project)

    async def record_initial_message(self, project_id: ProjectId, message_id: UUID) -> None:
        """Keep the message that started the first run of the project, unless it has one."""
        await self._initial_messages.record_initial_message(project_id, message_id)


class SyncProjectsFacade:
    """The public API of the projects for a run that walks its steps without awaiting: the project
    of the run, and its name from the idea of its first run."""

    def __init__(self, naming: FirstRunNaming) -> None:
        self._naming = naming

    def project_of_any_owner(self, project_id: ProjectId) -> ProjectSnapshot | None:
        """The project of a run, whoever owns it; None when it is missing or deleted."""
        project = self._naming.project_of_any_owner(project_id)
        return None if project is None else ProjectSnapshot.of(project)

    def name_from_idea(self, project_id: ProjectId, idea: str) -> str | None:
        """Name the project after the idea, when it has no name. The name given, or None."""
        return self._naming.name_from_idea(project_id, idea)
