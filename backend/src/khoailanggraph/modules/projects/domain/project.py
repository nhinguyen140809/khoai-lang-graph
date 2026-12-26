"""A project of a user, who may open it, and what its first run leaves on it."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.domain import messages
from khoailanggraph.shared.entities.soft_deletion import SoftDeletable
from khoailanggraph.shared.kernel.run_defaults import RunDefaults
from khoailanggraph.shared.texts.plain_text import collapse_whitespace

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.texts.language import Language
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.user_id import UserId


# The longest name that a project takes from the idea of its first run.
NAME_FROM_IDEA_LENGTH = 60


class ProjectStatus(StrEnum):
    """Whether a project is in use or archived."""

    ACTIVE = "active"
    ARCHIVED = "archived"


@dataclass(slots=True, kw_only=True)
class Project(SoftDeletable):
    """A project: its name, the language its documents are written in, and the settings and
    models that its runs take when a request leaves them out. A project without a name is named
    by its first run.

    Its lifecycle: an archived project is put aside but keeps taking changes to its own fields; a
    deleted one takes nothing and reads like a missing one. A change to the status that the
    project has already changes nothing."""

    id: ProjectId
    owner_id: UserId
    name: str | None
    description: str | None
    status: ProjectStatus
    output_language: Language
    run_defaults: RunDefaults = field(default_factory=RunDefaults)
    model_overrides: dict[AgentRole, ModelId] = field(default_factory=dict)
    initial_message_id: UUID | None
    last_activity_at: datetime
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None

    def unless_deleted(self) -> Project | None:
        """The project, or None when it was deleted."""
        return None if self.is_deleted() else self

    def is_open_to(self, user_id: UserId) -> bool:
        """Whether the user may read and change the project: they own it and it is not deleted."""
        return not self.is_deleted() and self.owner_id == user_id

    def rename(self, name: str, now: datetime) -> None:
        """Give the project a name, the text without the whitespace around it; the name it has
        changes nothing."""
        self.check_not_deleted(messages.PROJECT_NOT_FOUND)
        if name.strip() == self.name:
            return
        self.name = name.strip()
        self.updated_at = now

    def describe(self, description: str | None, now: datetime) -> None:
        """Give the project a description, or none; the description it has changes nothing."""
        self.check_not_deleted(messages.PROJECT_NOT_FOUND)
        if description == self.description:
            return
        self.description = description
        self.updated_at = now

    def change_run_defaults(self, run_defaults: RunDefaults, now: datetime) -> None:
        """The settings that the runs of the project take when a request leaves them out; the
        settings it has change nothing."""
        self.check_not_deleted(messages.PROJECT_NOT_FOUND)
        if run_defaults == self.run_defaults:
            return
        self.run_defaults = run_defaults
        self.updated_at = now

    def change_model_overrides(
        self, model_overrides: dict[AgentRole, ModelId], now: datetime
    ) -> None:
        """The model that each agent role uses in the runs of the project, in place of its
        default; the models it has change nothing."""
        self.check_not_deleted(messages.PROJECT_NOT_FOUND)
        if model_overrides == self.model_overrides:
            return
        self.model_overrides = model_overrides
        self.updated_at = now

    def archive(self, now: datetime) -> None:
        """Put the project aside; it keeps its fields and takes changes to them."""
        self.check_not_deleted(messages.PROJECT_NOT_FOUND)
        if self.status is not ProjectStatus.ARCHIVED:
            self.status = ProjectStatus.ARCHIVED
            self.updated_at = now

    def restore(self, now: datetime) -> None:
        """Put an archived project back in use."""
        self.check_not_deleted(messages.PROJECT_NOT_FOUND)
        if self.status is not ProjectStatus.ACTIVE:
            self.status = ProjectStatus.ACTIVE
            self.updated_at = now

    def delete(self, now: datetime) -> None:
        """Delete the project: from then on it leaves the lists and reads like a missing one."""
        self.check_not_deleted(messages.PROJECT_NOT_FOUND)
        self.deleted_at = now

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
        words = collapse_whitespace(idea)
        name = words[:NAME_FROM_IDEA_LENGTH].rstrip()
        if not name:
            return None
        self.name = name
        return name
