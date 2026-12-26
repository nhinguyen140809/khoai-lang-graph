"""The trace of the calls to the models: the factory attaches it to every model, so the code that
calls a model does not know of it."""

from __future__ import annotations

from typing import TYPE_CHECKING

import langsmith
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import ChatGeneration

from khoailanggraph.modules.model_access.infrastructure.usage_handler import UsageHandler
from khoailanggraph.shared.observability.genai import (
    TokenCounts,
    open_model_call,
    text_part,
    tool_call_part,
)

if TYPE_CHECKING:
    from uuid import UUID

    from langchain_core.language_models.chat_models import BaseChatModel
    from langchain_core.messages import BaseMessage
    from langchain_core.outputs import LLMResult

    from khoailanggraph.modules.model_access.domain.model_registry import ModelFacts
    from khoailanggraph.shared.observability.genai import Message, ModelCallSpan

# The names of the roles of a message in the semantic conventions; the others are the same.
ROLES = {"human": "user", "ai": "assistant"}


def turn_off_langsmith() -> None:
    """Keep LangChain from sending the calls to the LangSmith cloud, whatever the environment says:
    the content of a project leaves the process only for the configured trace viewer."""
    langsmith.configure(enabled=False)


def with_trace(
    model: BaseChatModel, model_id: str, prices: ModelFacts | None = None
) -> BaseChatModel:
    """The model, with a span for each call to it, which states the cost at `prices`."""
    model.callbacks = [ModelCallTracer(model_id, prices)]
    return model


class ModelCallTracer(BaseCallbackHandler):
    """Opens a span when a call to the model starts and ends it with the answer or the error."""

    def __init__(self, model_id: str, prices: ModelFacts | None) -> None:
        self._model_id = model_id
        self._prices = prices
        self._open: dict[UUID, ModelCallSpan] = {}

    def on_chat_model_start(
        self,
        serialized: dict[str, object],  # noqa: ARG002 - the signature of LangChain
        messages: list[list[BaseMessage]],
        *,
        run_id: UUID,
        **kwargs: object,  # noqa: ARG002 - the signature of LangChain
    ) -> None:
        """A call starts."""
        provider, _, model = self._model_id.partition(":")
        sent = [_message_of(message) for batch in messages for message in batch]
        self._open[run_id] = open_model_call(provider, model, sent)

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: object) -> None:
        """The answer is complete."""
        if (span := self._open.pop(run_id, None)) is None:
            return
        counted = UsageHandler()
        counted.on_llm_end(response, **kwargs)
        answers = [
            _message_of(generation.message)
            for generations in response.generations
            for generation in generations
            if isinstance(generation, ChatGeneration)
        ]
        span.answer(
            answers,
            TokenCounts(
                counted.input_tokens,
                counted.output_tokens,
                counted.cache_read_tokens,
                counted.cache_write_tokens,
            ),
        )
        span.set({"khoai.cost_usd": counted.usage(self._prices, 0).cost_usd})
        span.end()

    def on_llm_error(
        self,
        error: BaseException,
        *,
        run_id: UUID,
        **kwargs: object,  # noqa: ARG002 - the signature of LangChain
    ) -> None:
        """The call failed."""
        if (span := self._open.pop(run_id, None)) is not None:
            span.fail(error)
            span.end()


def _message_of(message: BaseMessage) -> Message:
    parts = [text_part(text)] if (text := str(message.text)) else []
    calls = getattr(message, "tool_calls", [])
    parts += [tool_call_part(call["id"], call["name"], call["args"]) for call in calls]
    return {"role": ROLES.get(message.type, message.type), "parts": parts}
