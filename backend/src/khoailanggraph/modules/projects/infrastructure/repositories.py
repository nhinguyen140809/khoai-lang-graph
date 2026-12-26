"""The repositories of the projects over their table, in the transaction of the caller: one for
callers that await and one for callers that do not."""

from __future__ import annotations

from dataclasses import asdict
from typing import TYPE_CHECKING

from pydantic import TypeAdapter
from sqlalchemy import select

from khoailanggraph.modules.projects.domain.project import Project, ProjectStatus
from khoailanggraph.modules.projects.domain.repositories import (
    ProjectRepository,
    SyncProjectRepository,
)
from khoailanggraph.modules.projects.infrastructure.tables import ProjectRow
from khoailanggraph.shared.database.json_bytes import json_bytes, read_object
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.run_defaults import RunDefaults
from khoailanggraph.shared.texts.language import Language
from khoailanggraph.shared.time.utc import assume_utc, assume_utc_or_none, to_naive_utc
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime

    from sqlalchemy.ext.asyncio import AsyncSession
    from sqlalchemy.orm import Session

    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.user_id import UserId

# Reads the run defaults and the model overrides kept as JSON, checking each field.
_RUN_DEFAULTS = TypeAdapter(RunDefaults)
_MODEL_OVERRIDES = TypeAdapter(dict[AgentRole, ModelId])


def _project_of(row: ProjectRow) -> Project:
    return Project(
        id=row.id,
        owner_id=row.owner_id,
        name=row.name,
        description=row.description,
        status=ProjectStatus(row.status),
        output_language=Language(row.output_language),
        run_defaults=_RUN_DEFAULTS.validate_python(read_object(row.run_config_json)),
        model_overrides=_MODEL_OVERRIDES.validate_python(read_object(row.model_overrides_json)),
        initial_message_id=row.initial_message_id,
        last_activity_at=assume_utc(row.last_activity_at),
        created_at=assume_utc(row.created_at),
        updated_at=assume_utc(row.updated_at),
        deleted_at=assume_utc_or_none(row.deleted_at),
    )


def _write_project(row: ProjectRow, project: Project) -> None:
    row.owner_id = project.owner_id
    row.name = project.name
    row.description = project.description
    row.status = project.status
    row.output_language = project.output_language
    row.run_config_json = json_bytes(asdict(project.run_defaults))
    row.model_overrides_json = json_bytes(project.model_overrides)
    row.initial_message_id = project.initial_message_id
    row.last_activity_at = project.last_activity_at
    row.created_at = project.created_at
    row.updated_at = project.updated_at
    row.deleted_at = project.deleted_at


class SqlProjectRepository(ProjectRepository):
    """The projects in the `projects` table."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, project_id: ProjectId) -> Project | None:
        """The project with this id, deleted or not; None when there is none."""
        row = await self._db.get(ProjectRow, project_id)
        return None if row is None else _project_of(row)

    async def of_owner(
        self, owner_id: UserId, status: ProjectStatus, last_activity_after: datetime | None
    ) -> Sequence[Project]:
        """The projects of an owner with a status that are not deleted, the latest activity
        first; only those with activity after a time when one is given."""
        statement = select(ProjectRow).where(
            ProjectRow.owner_id == owner_id,
            ProjectRow.status == status,
            ProjectRow.deleted_at.is_(None),
        )
        if last_activity_after is not None:
            statement = statement.where(
                ProjectRow.last_activity_at > to_naive_utc(last_activity_after)
            )
        rows = await self._db.scalars(
            statement.order_by(ProjectRow.last_activity_at.desc(), ProjectRow.id)
        )
        return [_project_of(row) for row in rows]

    async def ids_of_owner(self, owner_id: UserId) -> list[ProjectId]:
        """The ids of the projects of an owner that are not deleted, archived ones included."""
        rows = await self._db.scalars(
            select(ProjectRow.id).where(
                ProjectRow.owner_id == owner_id, ProjectRow.deleted_at.is_(None)
            )
        )
        return list(rows)

    async def add(self, project: Project) -> None:
        """Keep a new project."""
        row = ProjectRow(id=project.id)
        _write_project(row, project)
        self._db.add(row)
        await self._db.flush()

    async def save(self, project: Project) -> None:
        """Keep the changes of a project."""
        row = await self._db.get_one(ProjectRow, project.id)
        _write_project(row, project)
        await self._db.flush()

    async def remove(self, project: Project) -> None:
        """See the port."""
        await self._db.delete(await self._db.get_one(ProjectRow, project.id))
        await self._db.flush()


class SyncSqlProjectRepository(SyncProjectRepository):
    """The projects in the `projects` table, for a caller that does not await."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def by_id(self, project_id: ProjectId) -> Project | None:
        """The project with this id, deleted or not; None when there is none."""
        row = self._db.get(ProjectRow, project_id)
        return None if row is None else _project_of(row)

    def save(self, project: Project) -> None:
        """Keep the changes of a project."""
        row = self._db.get_one(ProjectRow, project.id)
        _write_project(row, project)
        self._db.flush()
