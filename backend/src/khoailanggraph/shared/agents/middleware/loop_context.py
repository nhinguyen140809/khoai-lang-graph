"""How much of the conversation of a loop the model reads again at each turn.

A loop appends to its conversation, so that the start of each request stays the same and is cached.
Two things keep it within its size: a tool result above its limit keeps only its start, and once the
conversation passes its threshold every older tool result is replaced, in one pass, by a line that
says how to read it again. The pass changes the state of the loop, not only one request, so that the
conversation shrinks once and the loop appends again after it. The words of both notices come from
the caller.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING, override

import structlog
from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import BaseModel

from khoailanggraph.shared.agents.loop_state import LoopState
from khoailanggraph.shared.observability.tracing import current_span

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from langchain.agents.middleware import ToolCallRequest
    from langchain_core.messages import AnyMessage
    from langgraph.runtime import Runtime
    from langgraph.types import Command

    from khoailanggraph.shared.agents.tokens import TokenEstimator

logger = structlog.get_logger(__name__)


@dataclass(frozen=True)
class LoopContextLimits:
    """The size of the conversation of a loop, in estimated tokens; None for no limit.

    `result_max_tokens` is the most of one tool result that the model reads.
    `clear_above_tokens` is the size of the conversation above which older tool results are
    cleared."""

    result_max_tokens: int | None = None
    clear_above_tokens: int | None = None

    def __post_init__(self) -> None:
        for limit in (self.result_max_tokens, self.clear_above_tokens):
            if limit is not None and limit <= 0:
                msg = "a limit of the context of a loop is above 0"
                raise ValueError(msg)


@dataclass(frozen=True)
class LoopContextWords:
    """What the model reads in place of the part of a tool result that it no longer sees."""

    # After the start of a cut result: the tokens shown and the tokens of the whole result.
    result_cut: Callable[[int, int], str]
    # In place of a cleared result: the name of the tool and the arguments of its call.
    result_cleared: Callable[[str, Mapping[str, object]], str]


class LoopContext(AgentMiddleware[LoopState, None, BaseModel]):
    """Keeps the conversation of one loop within its limits."""

    state_schema = LoopState

    def __init__(
        self, limits: LoopContextLimits, words: LoopContextWords, estimator: TokenEstimator
    ) -> None:
        super().__init__()
        self._limits = limits
        self._words = words
        self._estimator = estimator

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """The result of the call, or its start and the notice of the cut when it is above its
        limit."""
        result = handler(tool_request)
        limit = self._limits.result_max_tokens
        if limit is None or not isinstance(result, ToolMessage):
            return result
        text = result.text
        total = self._estimator.tokens_in(text)
        if total <= limit:
            return result
        shown = text[: self._estimator.chars_in(limit)]
        notice = self._words.result_cut(self._estimator.tokens_in(shown), total)
        return result.model_copy(update={"content": f"{shown}\n\n{notice}"})

    @override
    def before_model(self, state: LoopState, runtime: Runtime[None]) -> dict[str, object] | None:
        """Above the threshold, replace each tool result before the last message of the model by
        the line that names its call, in the state of the loop."""
        del runtime
        threshold = self._limits.clear_above_tokens
        messages = state["messages"]
        before = self.tokens_of(messages)
        if threshold is None or before <= threshold:
            return None
        cleared = self._cleared(messages)
        if not cleared:
            return None
        after = before - sum(
            self._estimator.tokens_in(old.text) - self._estimator.tokens_in(new.text)
            for old, new in cleared
        )
        _trace(before, after, len(cleared))
        return {"messages": [new for _, new in cleared]}

    def tokens_of(self, messages: Sequence[AnyMessage]) -> int:
        """The estimated tokens of the conversation: the texts and the arguments of the calls."""
        return sum(self._estimator.tokens_in(_text_of(message)) for message in messages)

    def _cleared(self, messages: Sequence[AnyMessage]) -> list[tuple[ToolMessage, ToolMessage]]:
        """Each tool result before the last message of the model that its line makes shorter, with
        the line in its place under the same id, so that the state replaces it."""
        calls = {
            call["id"]: (call["name"], call["args"])
            for message in messages
            if isinstance(message, AIMessage)
            for call in message.tool_calls
        }
        replies = [at for at, item in enumerate(messages) if isinstance(item, AIMessage)]
        last_reply = replies[-1] if replies else 0
        cleared: list[tuple[ToolMessage, ToolMessage]] = []
        for message in messages[:last_reply]:
            if not isinstance(message, ToolMessage) or message.id is None:
                continue
            call = calls.get(message.tool_call_id)
            if call is None:
                continue
            line = self._words.result_cleared(*call)
            if len(line) < len(message.text):
                new = message.model_copy(update={"content": line, "artifact": None})
                cleared.append((message, new))
        return cleared


def _text_of(message: AnyMessage) -> str:
    if isinstance(message, AIMessage):
        calls = [json.dumps(call["args"]) for call in message.tool_calls]
        return "\n".join([message.text, *calls])
    return message.text


def _trace(before: int, after: int, cleared: int) -> None:
    """How much the clearing took out, in the log and as an event of the open span."""
    logger.info("loop context cleared", tokens_before=before, tokens_after=after, results=cleared)
    if (span := current_span()) is not None:
        attributes = {
            "khoai.loop_context.tokens_before": before,
            "khoai.loop_context.tokens_after": after,
            "khoai.loop_context.cleared_results": cleared,
        }
        span.add_event("loop_context_cleared", attributes, {})
