"""Builds the chat models; only the client of this package asks for one.

Every model id resolves through the model profiles (models.yaml), so production always uses a real
provider. A node never names a model and never builds one: it asks for the client of its role.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access.domain.model_registry import DEFAULT_CHARS_PER_TOKEN
from khoailanggraph.modules.model_access.infrastructure.providers import (
    OPENAI_COMPATIBLE,
    PROVIDERS,
    ModelSpec,
)
from khoailanggraph.modules.model_access.infrastructure.tracing import with_trace
from khoailanggraph.shared.agents.tokens import TokenEstimator
from khoailanggraph.shared.kernel.agent_role import AgentRole

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.modules.model_access.domain.model_registry import (
        ModelProfile,
        ModelRegistry,
    )
    from khoailanggraph.modules.model_access.infrastructure.llm_settings import LlmSettings
    from khoailanggraph.modules.model_access.infrastructure.providers import ModelProvider
    from khoailanggraph.shared.types.model_id import ModelId

# Counts the tokens of a text for a model whose profile gives no count of its own.
DEFAULT_ESTIMATOR = TokenEstimator(DEFAULT_CHARS_PER_TOKEN)


@dataclass(frozen=True)
class ServedModel:
    """A model ready to be called, with what is known of it. `profile` is its allowlist entry,
    None for a model that is not listed; `estimator` counts the tokens of a text for it."""

    model_id: ModelId
    chat: BaseChatModel
    provider: ModelProvider
    profile: ModelProfile | None
    estimator: TokenEstimator = DEFAULT_ESTIMATOR


class ModelFactory:
    """Builds each model once, with the settings and the model profiles it was given."""

    def __init__(self, registry: ModelRegistry, settings: LlmSettings) -> None:
        self._registry = registry
        self._settings = settings
        self._built: dict[tuple[ModelId, float | None], ServedModel] = {}

    @property
    def default_model_id(self) -> ModelId:
        """The model of a caller that names none."""
        return self._registry.default_model

    def of_role(
        self, agent: AgentRole, models: Mapping[AgentRole, ModelId] | None = None
    ) -> ServedModel:
        """The model an agent uses for a run that chose `models`: the choice of the run, else the
        default of the agent."""
        role = AgentRole(agent)
        chosen = (models or {}).get(role)
        model_id = self._registry.model_for_role(role) if chosen is None else chosen
        return self.of_model(model_id, self._registry.default_temperature)

    def of_model(self, model_id: ModelId, temperature: float | None = None) -> ServedModel:
        """The model of a `provider:model` id, whose calls are traced."""
        key = (model_id, temperature)
        if key not in self._built:
            self._built[key] = self._build(model_id, temperature)
        return self._built[key]

    def _build(self, model_id: ModelId, temperature: float | None) -> ServedModel:
        profile = self._registry.profile(model_id)
        provider = _provider_of(model_id, profile)
        spec = ModelSpec(
            name=model_id.partition(":")[2],
            temperature=temperature if profile is None or profile.accepts_temperature else None,
            max_retries=self._registry.max_retries,
            profile=profile,
            settings=self._settings,
        )
        chat = with_trace(provider.chat_model(spec), model_id, profile)
        estimator = self._registry.token_estimator(model_id)
        return ServedModel(model_id, chat, provider, profile, estimator)


def _provider_of(model_id: ModelId, profile: ModelProfile | None) -> ModelProvider:
    """The provider that serves a model: the one its id names, else the OpenAI-compatible one when
    the model has an address of its own."""
    name = model_id.partition(":")[0]
    if (provider := PROVIDERS.get(name)) is not None:
        return provider
    if profile is not None and profile.base_url:
        return OPENAI_COMPATIBLE
    msg = f"Unknown LLM provider '{name}' in model id '{model_id}'."
    raise ValueError(msg)
