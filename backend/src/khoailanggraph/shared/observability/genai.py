"""The spans of a call to a model and of a call of a tool, named by the OpenTelemetry semantic
conventions for generative AI, so that any viewer that knows them shows the messages and tokens."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.shared.observability.tracing import OpenSpan, open_span, span

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from khoailanggraph.shared.observability.tracing import Attributes

type Message = Mapping[str, object]


def text_part(text: str) -> Message:
    """The part of a message that is text."""
    return {"type": "text", "content": text}


def tool_call_part(call_id: str | None, name: str, arguments: object) -> Message:
    """The part of a message that asks for a call of a tool."""
    return {"type": "tool_call", "id": call_id, "name": name, "arguments": arguments}


@dataclass(frozen=True)
class TokenCounts:
    """The tokens of a call as the provider reports them; `input` holds the cached ones too."""

    input: int
    output: int
    cache_read: int = 0
    cache_write: int = 0


class ModelCallSpan(OpenSpan):
    """The span of one call to a model."""

    def answer(self, messages: Sequence[Message], tokens: TokenCounts) -> None:
        """What the model answered and the tokens it took."""
        self.set_payload("gen_ai.output.messages", messages)
        self.set(
            {
                "gen_ai.usage.input_tokens": tokens.input,
                "gen_ai.usage.output_tokens": tokens.output,
                "gen_ai.usage.cache_read.input_tokens": tokens.cache_read,
                "gen_ai.usage.cache_creation.input_tokens": tokens.cache_write,
            }
        )


def open_model_call(provider: str, model: str, messages: Sequence[Message]) -> ModelCallSpan:
    """Start the span of a call to a model. It may end in another thread."""
    attributes: Attributes = {
        "gen_ai.operation.name": "chat",
        "gen_ai.provider.name": provider,
        "gen_ai.request.model": model,
    }
    opened = open_span(f"chat {model}", attributes, is_parent=False, span_type=ModelCallSpan)
    opened.set_payload("gen_ai.input.messages", messages)
    return opened


class ToolCallSpan(OpenSpan):
    """The span of one call of a tool."""

    def result(self, value: object) -> None:
        """What the tool gave back."""
        self.set_payload("gen_ai.tool.call.result", value)


@contextmanager
def tool_call(name: str, arguments: object) -> Iterator[ToolCallSpan]:
    """The span around a call of a tool; an exception marks it as failed."""
    attributes: Attributes = {"gen_ai.operation.name": "execute_tool", "gen_ai.tool.name": name}
    with span(f"execute_tool {name}", attributes, span_type=ToolCallSpan) as opened:
        opened.set_payload("gen_ai.tool.call.arguments", arguments)
        yield opened


def workflow_attributes(name: str, conversation_id: str) -> Attributes:
    """The attributes of a span that executes a workflow for a conversation."""
    return {
        "gen_ai.operation.name": "invoke_workflow",
        "gen_ai.workflow.name": name,
        "gen_ai.conversation.id": conversation_id,
    }
