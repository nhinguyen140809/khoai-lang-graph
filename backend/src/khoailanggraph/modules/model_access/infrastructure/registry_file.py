"""Reads the model registry from `config/models.yaml` (README: Model Configuration) and the
published prices it refers to, `config/model_prices.json`, which `scripts/sync_model_prices.py`
writes."""

from __future__ import annotations

from dataclasses import replace
from functools import lru_cache
from typing import TYPE_CHECKING

from pydantic import BaseModel, Field, PositiveFloat
from yaml import safe_load

from khoailanggraph.modules.model_access.domain.model_registry import (
    DEFAULT_CHARS_PER_TOKEN,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TEMPERATURE,
    ModelProfile,
    ModelRegistry,
)
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.types.model_capability import ModelCapability
from khoailanggraph.shared.types.model_id import ModelId

if TYPE_CHECKING:
    from pathlib import Path

    from khoailanggraph.modules.model_access.infrastructure.llm_settings import LlmSettings
    from khoailanggraph.shared.types.open_types import JsonDocument


class PublishedFacts(BaseModel):
    """The context window and the prices of one model, as the prices file writes them."""

    context_window: int
    input_price_per_mtok: float | None = None
    output_price_per_mtok: float | None = None
    cache_read_price_per_mtok: float | None = None
    cache_write_price_per_mtok: float | None = None


class PublishedPrices(BaseModel):
    """The prices file: where its prices come from, and the facts of each model it lists."""

    source: str
    models: dict[str, PublishedFacts]


class _AllowlistEntry(PublishedFacts):
    """One entry of the allowlist of the models file, completed with its published facts."""

    id: ModelId
    label: str
    priced_as: ModelId | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    capabilities: list[ModelCapability] = Field(default_factory=list)
    allowed_roles: list[AgentRole] | None = None
    without_reasoning: dict[str, str] = Field(default_factory=dict)
    chars_per_token: PositiveFloat | None = None
    accepts_temperature: bool = True

    def profile(self) -> ModelProfile:
        return ModelProfile(
            id=self.id,
            label=self.label,
            context_window=self.context_window,
            input_price_per_mtok=self.input_price_per_mtok,
            output_price_per_mtok=self.output_price_per_mtok,
            cache_read_price_per_mtok=self.cache_read_price_per_mtok,
            cache_write_price_per_mtok=self.cache_write_price_per_mtok,
            priced_as=self.priced_as,
            base_url=self.base_url,
            api_key_env=self.api_key_env,
            capabilities=tuple(self.capabilities),
            allowed_roles=None if self.allowed_roles is None else tuple(self.allowed_roles),
            without_reasoning=self.without_reasoning,
            chars_per_token=self.chars_per_token,
            accepts_temperature=self.accepts_temperature,
        )


def _profile_of(entry: dict[str, object], prices_file: Path) -> ModelProfile:
    """An allowlist entry, completed with the published facts of the model it is priced as."""
    priced_as = entry.get("priced_as")
    if priced_as is None:
        return _AllowlistEntry.model_validate(entry).profile()
    published = PublishedPrices.model_validate_json(prices_file.read_text(encoding="utf-8"))
    facts = published.models.get(str(priced_as))
    if facts is None:
        msg = (
            f"Model '{entry.get('id')}' is priced as '{priced_as}', which {prices_file} does not "
            "list; run scripts/sync_model_prices.py."
        )
        raise ValueError(msg)
    return _AllowlistEntry.model_validate({**facts.model_dump(), **entry}).profile()


def load_registry(settings: LlmSettings) -> ModelRegistry:
    """The model profiles of the configured files, parsed once for each pair of files, with the
    default model of the settings when they name one; an empty value names none. A missing file, or
    a config that names no default model, is an error: no model is chosen in its place."""
    registry = _parsed(settings.models_config_file, settings.model_prices_file)
    if not settings.default_model:
        return registry
    return replace(registry, default_model=settings.default_model)


@lru_cache
def _parsed(path: Path, prices: Path) -> ModelRegistry:
    raw: JsonDocument = safe_load(path.read_text(encoding="utf-8")) or {}
    defaults = raw.get("defaults") or {}
    default_model = defaults.get("model")
    if not default_model:
        msg = f"The models config {path} names no default model (defaults.model)."
        raise ValueError(msg)
    return ModelRegistry(
        default_model=ModelId(str(default_model)),
        default_temperature=float(defaults.get("temperature", DEFAULT_TEMPERATURE)),
        max_retries=int(defaults.get("max_retries", DEFAULT_MAX_RETRIES)),
        chars_per_token=float(defaults.get("chars_per_token", DEFAULT_CHARS_PER_TOKEN)),
        roles={
            AgentRole(str(key)): ModelId(str(value))
            for key, value in (raw.get("roles") or {}).items()
        },
        allowlist=tuple(_profile_of(entry, prices) for entry in raw.get("allowlist", [])),
    )
