"""What the model layer asks of a provider."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.llm.registry import ModelProfile
    from khoailanggraph.settings import LlmSettings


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
