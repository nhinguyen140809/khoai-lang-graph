"""The catalog of models as the API serves it."""

from __future__ import annotations

from pydantic import BaseModel

from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.model_capability import ModelCapability


class ModelCatalogEntry(BaseModel):
    """A model a user may pick (GET /models), with the agent roles of the workflow it serves."""

    model_id: str
    provider: str
    display_name: str
    capabilities: list[ModelCapability]
    context_window: int
    input_price_per_mtok: float | None
    output_price_per_mtok: float | None
    cache_read_price_per_mtok: float | None
    cache_write_price_per_mtok: float | None
    allowed_roles: list[AgentRole]
