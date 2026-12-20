"""Builds the chat models; only the client of this package asks for one.

`get_chat_model(role, models)` resolves the role to a `provider:model` string
(run override > project > user > the role's models.yaml default; the run's
frozen map arrives as `models`) and builds, or
reuses, the chat model for it. Every model id resolves through the provider
registry (models.yaml) — production always uses a real provider.

A node never hard-codes a model and never builds a chat model itself
(CONTRIBUTING: LangGraph/agents): it asks for the client of its role.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from khoailanggraph.llm.providers import OPENAI_COMPATIBLE, PROVIDERS, ModelSpec
from khoailanggraph.llm.registry import default_registry, llm_settings, use_settings
from khoailanggraph.llm.tracing import with_trace

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.llm.providers import ModelProvider
    from khoailanggraph.settings import LlmSettings

# The model that a caller gets here, named so that it needs no import of LangChain.
type ChatModel = BaseChatModel

_model_cache: dict[tuple[str, float | None], BaseChatModel] = {}


def configure_models(settings: LlmSettings) -> None:
    """Reach the models with these settings. Every process does this once, when it starts."""
    use_settings(settings)
    reset_model_cache()


def resolve_model_id(role: str, models: Mapping[str, str] | None = None) -> str:
    """The `provider:model` a role uses for this run, per the resolution order: the model that
    the run chose for the role, else the default of the role."""
    if models and role in models:
        return models[role]
    return default_registry().model_for_role(role)


def provider_of(model_id: str) -> ModelProvider:
    """The provider that serves a model: the one its id names, else the OpenAI-compatible one when
    the model has an address of its own."""
    name = model_id.partition(":")[0]
    if (provider := PROVIDERS.get(name)) is not None:
        return provider
    profile = default_registry().profile(model_id)
    if profile is not None and profile.base_url:
        return OPENAI_COMPATIBLE
    msg = f"Unknown LLM provider '{name}' in model id '{model_id}'."
    raise ValueError(msg)


def build_chat_model(model_id: str, temperature: float | None = None) -> BaseChatModel:
    """The chat model of a `provider:model` id, built by its provider."""
    registry = default_registry()
    spec = ModelSpec(
        name=model_id.partition(":")[2],
        temperature=temperature,
        max_retries=registry.max_retries,
        profile=registry.profile(model_id),
        settings=llm_settings(),
    )
    return provider_of(model_id).chat_model(spec)


def get_chat_model(role: str, models: Mapping[str, str] | None = None) -> BaseChatModel:
    """The chat model a node with `role` uses for a run that chose `models`."""
    model_id = resolve_model_id(role, models)
    return chat_model_of(model_id, default_registry().default_temperature)


def chat_model_of(model_id: str, temperature: float | None = None) -> BaseChatModel:
    """The model of the id, whose calls are traced; built once and then reused."""
    key = (model_id, temperature)
    if key not in _model_cache:
        _model_cache[key] = with_trace(build_chat_model(model_id, temperature), model_id)
    return _model_cache[key]


def options_without_reasoning(model_id: str) -> Mapping[str, str]:
    """The options for `bind_tools` that make a model answer a small task at once, without its
    reasoning. Empty for a model that cannot do that."""
    profile = default_registry().profile(model_id)
    return {} if profile is None else profile.without_reasoning


def reset_model_cache() -> None:
    """Drop the cached models; each run (and test) starts with fresh ones."""
    _model_cache.clear()
