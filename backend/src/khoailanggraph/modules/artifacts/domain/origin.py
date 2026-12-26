"""Who made a change: an agent of a run or the user, and where the change came from."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import uuid

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.types.user_id import UserId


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
    def of_user(cls, user_id: UserId) -> Origin:
        """A change that the user made."""
        return cls(actor=Actor.USER, user_id=user_id)

    @classmethod
    def of_agent(
        cls,
        agent_role: AgentRole | None = None,
        run_id: RunId | None = None,
        step_id: uuid.UUID | None = None,
    ) -> Origin:
        """A change that an agent made, in a step of a run when they are given."""
        return cls(actor=Actor.AGENT, agent_role=agent_role, run_id=run_id, step_id=step_id)
