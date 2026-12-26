"""The columns that store who made a change, an `Origin` of the shared types.

A row keeps an origin as five columns under a prefix: `created_` and `updated_` on an artifact or
an item, `changed_` on a revision. The three mixins give a model those columns; `read` and `write`
move an origin between a row and the value object.
"""

from __future__ import annotations

import uuid  # noqa: TC003 - SQLAlchemy resolves the `Mapped[...]` annotations at run time
from enum import StrEnum

from sqlalchemy import String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from khoailanggraph.shared.database.db import StrEnumType
from khoailanggraph.shared.types.agent_role import AgentRole  # noqa: TC001 - SQLAlchemy resolves the `Mapped[...]` annotations at run time
from khoailanggraph.shared.types.aggregate_ids import (  # noqa: TC001 - SQLAlchemy resolves the `Mapped[...]` annotations at run time
    RunId,
)
from khoailanggraph.shared.types.origin import Actor, Origin

__all__ = [
    "Actor",
    "ChangedOriginMixin",
    "CreatedOriginMixin",
    "Origin",
    "OriginColumns",
    "UpdatedOriginMixin",
    "read",
    "write",
]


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
