"""A model that a user may pick for an agent role, and the entry of the catalog that lists it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.types.model_capability import ModelCapability

# The id of a model names its provider before this separator, as in `openai:gpt-4o`.
PROVIDER_SEPARATOR = ":"


@dataclass(frozen=True, slots=True, kw_only=True)
class OfferedModel:
    """A model that the app serves, with what it offers. Prices are in US dollars per million
    tokens, None when not published. `allowed_roles` is None for a model that serves every agent
    role."""

    model_id: str
    display_name: str
    capabilities: tuple[ModelCapability, ...]
    context_window: int
    input_price_per_mtok: float | None
    output_price_per_mtok: float | None
    cache_read_price_per_mtok: float | None
    cache_write_price_per_mtok: float | None
    allowed_roles: tuple[AgentRole, ...] | None

    @property
    def provider(self) -> str:
        """The provider that its id names."""
        return self.model_id.partition(PROVIDER_SEPARATOR)[0]

    def served_roles(self, workflow_roles: tuple[AgentRole, ...]) -> tuple[AgentRole, ...]:
        """The agent roles it may serve: those it names, else every role of the workflow."""
        return workflow_roles if self.allowed_roles is None else self.allowed_roles


@dataclass(frozen=True, slots=True)
class CatalogEntry:
    """A model of the catalog with the agent roles of the workflow that it may serve."""

    model: OfferedModel
    served_roles: tuple[AgentRole, ...]
