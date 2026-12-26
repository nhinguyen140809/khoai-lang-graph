"""A project as another module reads it: a copy that cannot be changed, so that every change of a
project goes through the operations of the projects, which keep it."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
from types import MappingProxyType
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.projects.domain.project import Project, ProjectStatus
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.types.language import Language
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectSnapshot:
    """A project that is not deleted, as it was when it was read."""

    id: ProjectId
    owner_id: UserId
    name: str | None
    description: str | None
    status: ProjectStatus
    output_language: Language
    run_defaults: RunDefaults
    model_overrides: Mapping[AgentRole, ModelId]
    initial_message_id: UUID | None
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, project: Project) -> ProjectSnapshot:
        """The snapshot of a project; a change of either never reaches the other."""
        return cls(
            id=project.id,
            owner_id=project.owner_id,
            name=project.name,
            description=project.description,
            status=project.status,
            output_language=project.output_language,
            run_defaults=deepcopy(project.run_defaults),
            model_overrides=MappingProxyType(dict(project.model_overrides)),
            initial_message_id=project.initial_message_id,
            last_activity_at=project.last_activity_at,
            created_at=project.created_at,
            updated_at=project.updated_at,
        )
