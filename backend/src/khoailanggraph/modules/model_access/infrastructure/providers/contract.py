"""What the model layer asks of a provider.

Every provider says in its own way that an answer ended early. An adapter translates that into the
terms of this module, and nothing else knows the errors and the words of a provider.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.modules.model_access.domain.call_failures import EarlyFinish
    from khoailanggraph.modules.model_access.domain.model_registry import ModelProfile
    from khoailanggraph.modules.model_access.infrastructure.llm_settings import LlmSettings


@dataclass(frozen=True)
class ModelSpec:
    """The model to build: its name at the provider, its allowlist entry when it has one, and the
    settings of the models of the process."""

    name: str
    temperature: float | None
    max_retries: int
    profile: ModelProfile | None
    settings: LlmSettings


class ModelProvider(Protocol):
    """One provider of models. Its library is imported when it is first used, so that an
    installation never loads the library of a provider it does not call."""

    def chat_model(self, spec: ModelSpec) -> BaseChatModel:
        """The model, ready to be called."""
        ...

    @property
    def cache_mark(self) -> Mapping[str, object] | None:
        """The fields that mark the end of a block of text as the end of a cached start of the
        request, for a provider that caches only up to such a mark; None for a provider that caches
        every repeated start by itself."""
        ...

    def early_finish_in(self, metadata: Mapping[str, object]) -> EarlyFinish | None:
        """What the metadata of an answer says; None for an answer that is complete."""
        ...

    def early_finish_of(self, error: Exception) -> EarlyFinish | None:
        """The same for an error of the library; None for an error of another kind."""
        ...
