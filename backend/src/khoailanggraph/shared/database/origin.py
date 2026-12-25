"""Who made a change: the `Origin` value object and the columns that store it.

An origin is `actor` (`agent` or `user`), the agent role, the user, the run and
the step. A row keeps it as five columns under a prefix: `created_` and
`updated_` on an artifact or an item, `changed_` on a revision. The three
mixins give a model those columns; `read` and `write` move an origin between a
row and the value object.
"""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy resolves the `Mapped[...]` annotations at run time
from dataclasses import dataclass
from enum import StrEnum

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.shared.database.db import StrEnumType
from khoailanggraph.shared.types.agent_role import AgentRole  # noqa: TC001 - SQLAlchemy resolves the `Mapped[...]` annotations at run time
from khoailanggraph.shared.types.aggregate_ids import (  # noqa: TC001 - SQLAlchemy resolves the `Mapped[...]` annotations at run time
    RunId,
    UserId,
)


class Actor(StrEnum):
    """Who made a change: an agent of a run or the user."""

    AGENT = "agent"
    USER = "user"


@dataclass(frozen=True)
class Origin:
    """The actor of a change and where it came from."""

    actor: Actor
    agent_role: AgentRole | None = None
    user_id: UserId | None = None
    run_id: RunId | None = None
    step_id: uuid.UUID | None = None

    @classmethod
    def of_user(cls, user_id: UserId) -> Origin:  # noqa: D102 - older than the rule
        return cls(actor=Actor.USER, user_id=user_id)

    @classmethod
    def of_agent(  # noqa: D102 - older than the rule
        cls,
        agent_role: AgentRole | None = None,
        run_id: RunId | None = None,
        step_id: uuid.UUID | None = None,
    ) -> Origin:
        return cls(actor=Actor.AGENT, agent_role=agent_role, run_id=run_id, step_id=step_id)


class CreatedOriginMixin:  # noqa: D101 - older than the rule
    created_actor: Mapped[Actor] = mapped_column(
        StrEnumType(Actor), default=Actor.AGENT, nullable=False
    )
    created_agent_role: Mapped[AgentRole | None] = mapped_column(String, nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    created_run_id: Mapped[RunId | None] = mapped_column(Uuid(), nullable=True)
    created_step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)


class UpdatedOriginMixin:  # noqa: D101 - older than the rule
    updated_actor: Mapped[Actor] = mapped_column(
        StrEnumType(Actor), default=Actor.AGENT, nullable=False
    )
    updated_agent_role: Mapped[AgentRole | None] = mapped_column(String, nullable=True)
    updated_by_user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    updated_run_id: Mapped[RunId | None] = mapped_column(Uuid(), nullable=True)
    updated_step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)


class ChangedOriginMixin:  # noqa: D101 - older than the rule
    changed_actor: Mapped[Actor] = mapped_column(
        StrEnumType(Actor), default=Actor.AGENT, nullable=False
    )
    changed_agent_role: Mapped[AgentRole | None] = mapped_column(String, nullable=True)
    changed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)
    changed_run_id: Mapped[RunId | None] = mapped_column(Uuid(), nullable=True)
    changed_step_id: Mapped[uuid.UUID | None] = mapped_column(nullable=True)


class OriginColumns(StrEnum):
    """The prefix of the columns of a row that hold one origin: who created the row, who changed it
    last, or who made the change that a revision records."""

    CREATED = "created"
    UPDATED = "updated"
    CHANGED = "changed"


def write(row: object, prefix: OriginColumns, origin: Origin) -> None:
    """Store `origin` in the columns `<prefix>_actor`, `<prefix>_agent_role`, ... of `row`."""
    setattr(row, f"{prefix}_actor", origin.actor)
    setattr(row, f"{prefix}_agent_role", origin.agent_role)
    setattr(row, f"{prefix}_by_user_id", origin.user_id)
    setattr(row, f"{prefix}_run_id", origin.run_id)
    setattr(row, f"{prefix}_step_id", origin.step_id)


def read(row: object, prefix: OriginColumns) -> Origin:
    """The origin stored under `prefix` in `row`."""
    return Origin(
        actor=getattr(row, f"{prefix}_actor"),
        agent_role=getattr(row, f"{prefix}_agent_role"),
        user_id=getattr(row, f"{prefix}_by_user_id"),
        run_id=getattr(row, f"{prefix}_run_id"),
        step_id=getattr(row, f"{prefix}_step_id"),
    )
