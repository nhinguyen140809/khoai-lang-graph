"""What the projects need to keep and find their projects; the infrastructure implements it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from khoailanggraph.modules.projects.domain.project import Project, ProjectStatus
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.user_id import UserId


class ProjectRepository(Protocol):
    """The projects, in the transaction of the caller."""

    async def by_id(self, project_id: ProjectId) -> Project | None:
        """The project with this id, deleted or not; None when there is none."""
        ...

    async def of_owner(
        self, owner_id: UserId, status: ProjectStatus, last_activity_after: datetime | None
    ) -> Sequence[Project]:
        """The projects of an owner with a status that are not deleted, the latest activity
        first; only those with activity after a time when one is given."""
        ...

    async def ids_of_owner(self, owner_id: UserId) -> Sequence[ProjectId]:
        """The ids of the projects of an owner that are not deleted, archived ones included."""
        ...

    async def add(self, project: Project) -> None:
        """Keep a new project."""
        ...

    async def save(self, project: Project) -> None:
        """Keep the changes of a project."""
        ...

    async def remove(self, project: Project) -> None:
        """Delete the project for good."""
        ...


class SyncProjectRepository(Protocol):
    """The projects, in the transaction of a caller that does not await, such as a run walking its
    steps."""

    def by_id(self, project_id: ProjectId) -> Project | None:
        """The project with this id, deleted or not; None when there is none."""
        ...

    def save(self, project: Project) -> None:
        """Keep the changes of a project."""
        ...
