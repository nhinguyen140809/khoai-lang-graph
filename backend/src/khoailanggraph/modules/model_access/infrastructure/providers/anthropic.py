"""The models of Anthropic."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.model_access.domain.call_failures import EarlyFinish
from khoailanggraph.modules.model_access.infrastructure.providers.contract import ModelProvider

if TYPE_CHECKING:
    from collections.abc import Mapping

    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.modules.model_access.infrastructure.providers.contract import ModelSpec


# The field of a block of text that ends the cached start of a request.
CACHE_MARK = {"cache_control": {"type": "ephemeral"}}

# The values of `stop_reason` for an answer that is not complete.
EARLY_STOP_REASONS = {
    "refusal": EarlyFinish.REFUSAL,
    "max_tokens": EarlyFinish.LENGTH,
    "model_context_window_exceeded": EarlyFinish.LENGTH,
}


class AnthropicModelProvider(ModelProvider):
    """Calls the API of Anthropic."""

    @property
    def cache_mark(self) -> Mapping[str, object]:
        """Anthropic caches only up to a `cache_control` mark, for five minutes by default."""
        return CACHE_MARK

    def chat_model(self, spec: ModelSpec) -> BaseChatModel:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """The model; the library reads the key from the environment itself."""
        from langchain_anthropic import ChatAnthropic  # noqa: PLC0415 - loaded only when used

        return ChatAnthropic(
            model=spec.name,
            temperature=spec.temperature,
            timeout=spec.settings.llm_call_timeout.total_seconds(),
        )

    def early_finish_in(self, metadata: Mapping[str, object]) -> EarlyFinish | None:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """What the `stop_reason` of the answer says."""
        return EARLY_STOP_REASONS.get(str(metadata.get("stop_reason")))

    def early_finish_of(self, error: Exception) -> EarlyFinish | None:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """None: the library raises no error for an answer that ended early."""
        del error
        return None
