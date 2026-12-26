"""The catalog of models as the API serves it."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.types.model_capability import ModelCapability

if TYPE_CHECKING:
    from khoailanggraph.modules.model_catalog.domain.offered_model import CatalogEntry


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


def catalog_entry_response(entry: CatalogEntry) -> ModelCatalogEntry:
    """The entry as the API serves it."""
    model = entry.model
    return ModelCatalogEntry(
        model_id=model.model_id,
        provider=model.provider,
        display_name=model.display_name,
        capabilities=list(model.capabilities),
        context_window=model.context_window,
        input_price_per_mtok=model.input_price_per_mtok,
        output_price_per_mtok=model.output_price_per_mtok,
        cache_read_price_per_mtok=model.cache_read_price_per_mtok,
        cache_write_price_per_mtok=model.cache_write_price_per_mtok,
        allowed_roles=list(entry.served_roles),
    )
