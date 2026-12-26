"""What the operations of the accounts need from outside the module, besides the repositories,
the clock and the ids of the shared types, and the hashing of passwords that the domain declares:
the hashing of tokens, and the rules of the workflow that the settings of a user must follow."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Collection

    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.types.errors import FieldProblem
    from khoailanggraph.shared.types.model_id import ModelId


class SessionTokens(Protocol):
    """Makes the raw token of a new session, and the hash of a token that is kept in its place."""

    def new_token(self) -> str:
        """A new raw token, held only by the browser."""
        ...

    def token_hash(self, token: str) -> str:
        """The hash of a token, the only form of it that is kept."""
        ...


class RunDefaultsRules(Protocol):
    """The rules of the workflow that the run defaults of a user follow."""

    def run_defaults_problems(self, prefix: str, defaults: RunDefaults) -> list[FieldProblem]:
        """The problems of run defaults, each at the path of its field under `prefix`."""
        ...


class AgentRoles(Protocol):
    """The agent roles of the workflow, and which models may serve each."""

    def role_names(self) -> Collection[str]:
        """The names of the agent roles."""
        ...

    def model_problems(self, agent_role: AgentRole, model_id: ModelId) -> list[str]:
        """Why a model may not serve an agent role; empty when it may."""
        ...
