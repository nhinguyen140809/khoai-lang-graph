"""A project of a user, who may open it, and what its first run leaves on it."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.language import Language


# The longest name that a project takes from the idea of its first run.
NAME_FROM_IDEA_LENGTH = 60


class ProjectStatus(StrEnum):
    """Whether a project is in use or archived."""

    ACTIVE = "active"
    ARCHIVED = "archived"


@dataclass(slots=True, kw_only=True)
class Project:
    """A project: its name, the language its documents are written in, and the settings and
    models that its runs take when a request leaves them out. A project without a name is named
    by its first run."""

    id: UUID
    owner_id: UUID
    name: str | None
    description: str | None
    status: ProjectStatus
    output_language: Language
    run_defaults: RunDefaults = field(default_factory=RunDefaults)
    model_overrides: dict[AgentRole, str] = field(default_factory=dict)
    initial_message_id: UUID | None
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    def is_deleted(self) -> bool:
        """Whether the project was deleted."""
        return self.deleted_at is not None

    def unless_deleted(self) -> Project | None:
        """The project, or None when it was deleted."""
        return None if self.is_deleted() else self

    def is_open_to(self, user_id: UUID) -> bool:
        """Whether the user may read and change the project: they own it and it is not deleted."""
        return not self.is_deleted() and self.owner_id == user_id

    def record_initial_message(self, message_id: UUID) -> bool:
        """Keep the message that started the first run of the project; a project that has one
        keeps it. Whether the message was kept."""
        if self.initial_message_id is not None:
            return False
        self.initial_message_id = message_id
        return True

    def name_from_idea(self, idea: str) -> str | None:
        """Name a project that has no name after the idea of its first run: the words of the idea
        with single spaces, cut at `NAME_FROM_IDEA_LENGTH`. A name that the user gave is never
        replaced. The name given, or None when the project keeps its name or the idea is empty."""
        if self.name is not None:
            return None
        words = " ".join(idea.split())
        name = words[:NAME_FROM_IDEA_LENGTH].rstrip()
        if not name:
            return None
        self.name = name
        return name
