"""A summary of the older part of a long conversation, kept so that a later reader is given the
same summary instead of a new one."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


@dataclass(frozen=True, slots=True, kw_only=True)
class MemoryScope:
    """The conversation that a summary covers: its kind, its id (the thread, the transcript of the
    interview or the run), and the role whose journals it covers, only for `ROLE_RUN`."""

    kind: MemoryScopeKind
    scope_id: UUID
    agent_role: AgentRole | None = None

    def __post_init__(self) -> None:
        if (self.kind is MemoryScopeKind.ROLE_RUN) != (self.agent_role is not None):
            msg = "only a summary of the journals of a role names the role"
            raise ValueError(msg)


@dataclass(frozen=True, slots=True, kw_only=True)
class MemorySummary:
    """A summary of the parts of a conversation from `first_source_id` to `last_source_id`, both
    included. It never changes: a later summary covers later parts and is read instead, and the
    parts it covers are never deleted, so it can be made again from them. `created_in_step_id` is
    the step whose transaction saved it; None for a summary of a thread."""

    id: UUID
    project_id: ProjectId
    scope: MemoryScope
    first_source_id: UUID
    last_source_id: UUID
    content: str
    model_id: str
    prompt_version: int
    created_in_step_id: UUID | None
    created_at: datetime

    def __post_init__(self) -> None:
        if not self.content.strip():
            msg = "a summary has some content"
            raise ValueError(msg)
        if self.prompt_version < 1:
            msg = "the version of a summary prompt is at least 1"
            raise ValueError(msg)
