"""Collects what one call to a chat model of LangChain used: the tokens that the provider reports
beside the answer."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from langchain_core.callbacks import BaseCallbackHandler

from khoailanggraph.modules.model_access.domain.call_cost import cost_of
from khoailanggraph.modules.usage import UsageTotals

if TYPE_CHECKING:
    from collections.abc import Callable
    from uuid import UUID

    from langchain_core.outputs import ChatGenerationChunk, GenerationChunk, LLMResult

    from khoailanggraph.modules.model_access.domain.model_registry import ModelFacts


class UsageHandler(BaseCallbackHandler):
    """Collects the token counts that the provider reports for the calls it is attached to, and
    hands the text the model generates to `on_text` while it is generated."""

    def __init__(self, on_text: Callable[[str], None] | None = None) -> None:
        self.text_sink = on_text
        self.input_tokens = 0
        self.output_tokens = 0
        self.cache_read_tokens = 0
        self.cache_write_tokens = 0

    def on_llm_new_token(
        self,
        token: object,
        *,
        chunk: GenerationChunk | ChatGenerationChunk | None = None,
        run_id: UUID,  # noqa: ARG002 - older than the rule
        parent_run_id: UUID | None = None,  # noqa: ARG002 - older than the rule
        tags: list[str] | None = None,  # noqa: ARG002 - older than the rule
        **kwargs: object,  # noqa: ARG002 - older than the rule
    ) -> None:
        """A piece of generated text; for an answer given as a tool call, the piece of its
        arguments."""
        if self.text_sink is None:
            return
        text = token if isinstance(token, str) else ""
        message = getattr(chunk, "message", None)
        for piece in getattr(message, "tool_call_chunks", None) or []:
            text += str(piece.get("args") or "")
        if text:
            self.text_sink(text)

    def on_llm_end(self, response: LLMResult, **kwargs: object) -> None:  # noqa: ARG002, D102 - older than the rule
        for generations in response.generations:
            for generation in generations:
                message = getattr(generation, "message", None)
                metadata = getattr(message, "usage_metadata", None)
                if not metadata:
                    continue
                details = metadata.get("input_token_details") or {}
                self.input_tokens += int(metadata.get("input_tokens", 0))
                self.output_tokens += int(metadata.get("output_tokens", 0))
                self.cache_read_tokens += int(details.get("cache_read", 0))
                self.cache_write_tokens += int(details.get("cache_creation", 0))

    def usage(self, prices: ModelFacts | None, duration_ms: int) -> UsageTotals:
        """What the attached calls used, at the prices of the model that served them. The provider
        reports the whole input; the usage keeps the part that did not touch the cache."""
        counted = UsageTotals(
            input_tokens=max(
                self.input_tokens - self.cache_read_tokens - self.cache_write_tokens, 0
            ),
            output_tokens=self.output_tokens,
            cache_read_tokens=self.cache_read_tokens,
            cache_write_tokens=self.cache_write_tokens,
            duration_ms=duration_ms,
        )
        return replace(counted, cost_usd=cost_of(prices, counted))
