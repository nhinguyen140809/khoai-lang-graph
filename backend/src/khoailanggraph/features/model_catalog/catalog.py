"""The models a user may pick, for the agent roles of the workflow in use."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.agents.requirements_engineering import latest_definition
from khoailanggraph.features.model_catalog.schemas import ModelCatalogEntry
from khoailanggraph.llm import AgentRole

if TYPE_CHECKING:
    from khoailanggraph.llm import ModelRegistry


def catalog_entries(registry: ModelRegistry) -> list[ModelCatalogEntry]:
    """The models of the registry, ordered by `model_id`; a model that names no roles serves every
    agent role of the workflow."""
    roles = [AgentRole(role) for role in latest_definition().roles.role_names()]
    return [
        ModelCatalogEntry(
            model_id=profile.id,
            provider=profile.id.partition(":")[0],
            display_name=profile.label,
            capabilities=profile.capabilities,
            context_window=profile.context_window,
            input_price_per_mtok=profile.input_price_per_mtok,
            output_price_per_mtok=profile.output_price_per_mtok,
            cache_read_price_per_mtok=profile.cache_read_price_per_mtok,
            cache_write_price_per_mtok=profile.cache_write_price_per_mtok,
            allowed_roles=roles if profile.allowed_roles is None else profile.allowed_roles,
        )
        for profile in sorted(registry.allowlist, key=lambda entry: entry.id)
    ]
