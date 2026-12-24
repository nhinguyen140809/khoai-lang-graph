"""The models of the registry of the process, as the catalog of models offers them: the composition
root joins the two, so that neither the catalog nor the model access imports the other."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.model_catalog.domain.offered_model import OfferedModel

if TYPE_CHECKING:
    from khoailanggraph.llm import ModelRegistry
    from khoailanggraph.llm.registry import ModelProfile


class RegistryOfferedModels:
    """The models that the allowlist of the registry names."""

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    def __call__(self) -> list[OfferedModel]:
        """The model of each allowlist entry, in the order of the file."""
        return [_offered_model(profile) for profile in self._registry.allowlist]


def _offered_model(profile: ModelProfile) -> OfferedModel:
    return OfferedModel(
        model_id=profile.id,
        display_name=profile.label,
        capabilities=tuple(profile.capabilities),
        context_window=profile.context_window,
        input_price_per_mtok=profile.input_price_per_mtok,
        output_price_per_mtok=profile.output_price_per_mtok,
        cache_read_price_per_mtok=profile.cache_read_price_per_mtok,
        cache_write_price_per_mtok=profile.cache_write_price_per_mtok,
        allowed_roles=None if profile.allowed_roles is None else tuple(profile.allowed_roles),
    )
