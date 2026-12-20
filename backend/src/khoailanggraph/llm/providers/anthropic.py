"""The models of Anthropic."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from langchain_core.language_models.chat_models import BaseChatModel

    from khoailanggraph.llm.providers.contract import ModelSpec


class AnthropicModelProvider:
    """Calls the API of Anthropic."""

    def chat_model(self, spec: ModelSpec) -> BaseChatModel:  # noqa: PLR6301 - the provider protocol calls it on an instance
        """The model; the library reads the key from the environment itself."""
        from langchain_anthropic import ChatAnthropic  # noqa: PLC0415 - loaded only when used

        return ChatAnthropic(
            model=spec.name,
            temperature=spec.temperature,
            timeout=spec.settings.llm_call_timeout.total_seconds(),
        )
