"""The models of Anthropic."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import SecretStr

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
        """The model, with the key of the settings. The answer streams,
        because the library refuses a call without streaming whose token cap could make it run
        for longer than ten minutes. A temperature is sent only when the model takes one."""
        from langchain_anthropic import ChatAnthropic  # noqa: PLC0415 - loaded only when used

        settings = spec.settings
        return ChatAnthropic(
            model=spec.name,
            api_key=SecretStr(settings.anthropic_api_key or ""),
            max_retries=spec.max_retries,
            max_tokens=settings.llm_max_output_tokens,
            streaming=True,
            timeout=settings.llm_call_timeout.total_seconds(),
            # None leaves the field out of the request.
            temperature=spec.temperature,
        )

    def early_finish_in(self, metadata: Mapping[str, object]) -> EarlyFinish | None:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """What the `stop_reason` of the answer says."""
        return EARLY_STOP_REASONS.get(str(metadata.get("stop_reason")))

    def early_finish_of(self, error: Exception) -> EarlyFinish | None:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """None: the library raises no error for an answer that ended early."""
        del error
        return None
