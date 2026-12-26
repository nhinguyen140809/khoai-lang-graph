"""The messages of the app as the messages of LangChain, and the other way around.

A message of the model keeps the message of LangChain that it came from, which goes back unchanged,
so that what the app does not model (the reasoning of the model, its signature, the metadata of the
provider) stays in the conversation.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.tool import tool_call

from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ToolCall,
    ToolResult,
    UnreadableToolCall,
    UserMessage,
)
from khoailanggraph.shared.agents.chat_messages import SystemMessage as AppSystemMessage

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from langchain_core.messages import ToolCall as LangChainToolCall

    from khoailanggraph.shared.agents.chat_messages import ChatMessage

# The type of a block of text in the content of a message, as LangChain names it.
TEXT_BLOCK = "text"
# The system and the first user message, which every request starts with.
_FIRST_PAIR = 2
# The status of the result of a call that failed, as LangChain names it.
FAILED_STATUS = "error"
DONE_STATUS = "success"


def langchain_messages(
    messages: Sequence[ChatMessage], cache_mark: Mapping[str, object] | None = None
) -> list[BaseMessage]:
    """The messages of the app as LangChain sends them.

    With a `cache_mark`, the provider caches only up to a mark: the stable start of the system and
    of the first user message ends with one, and in a conversation of several turns so does the last
    message, so that the next turn reuses all of the turns before it. That makes three marks; the
    providers that use marks allow four."""
    translated = [_langchain_message(message) for message in messages]
    if cache_mark is None:
        return translated
    marked = [
        _with_mark(message, original, cache_mark)
        for message, original in zip(translated, messages, strict=True)
    ]
    if len(messages) > _FIRST_PAIR and not isinstance(messages[-1], AssistantMessage):
        marked[-1] = _marked_whole(marked[-1], cache_mark)
    return marked


def assistant_message(reply: AIMessage) -> AssistantMessage:
    """A message of the model in the words of the app."""
    return AssistantMessage(
        text=reply.text,
        tool_calls=tuple(
            ToolCall(call["id"] or "", call["name"], call["args"]) for call in reply.tool_calls
        ),
        unreadable_tool_calls=tuple(
            UnreadableToolCall(call["id"] or "", call["error"]) for call in reply.invalid_tool_calls
        ),
        provider_message=reply,
    )


def _langchain_message(message: ChatMessage) -> BaseMessage:
    match message:
        case AppSystemMessage(text=text):
            return SystemMessage(content=text)
        case UserMessage(text=text):
            return HumanMessage(content=text)
        case AssistantMessage(provider_message=AIMessage() as original):
            return original
        case AssistantMessage():
            return AIMessage(content=message.text, tool_calls=_tool_calls_of(message))
        case ToolResult():
            status = FAILED_STATUS if message.failed else DONE_STATUS
            return ToolMessage(content=message.text, tool_call_id=message.call_id, status=status)


def _with_mark(
    message: BaseMessage, original: ChatMessage, cache_mark: Mapping[str, object]
) -> BaseMessage:
    """The message with a mark at the end of its stable start, when it has one."""
    if not isinstance(original, AppSystemMessage | UserMessage) or not original.stable_prefix_chars:
        return message
    cut = original.stable_prefix_chars
    blocks = [_text_block(original.text[:cut], cache_mark)]
    if rest := original.text[cut:]:
        blocks.append(_text_block(rest, None))
    return message.model_copy(update={"content": blocks})


def _marked_whole(message: BaseMessage, cache_mark: Mapping[str, object]) -> BaseMessage:
    """The message with a mark at its end: its last block of text carries the mark."""
    content = message.content
    if isinstance(content, str):
        return message.model_copy(update={"content": [_text_block(content, cache_mark)]})
    *head, last = content
    if isinstance(last, dict) and last.get("type") == TEXT_BLOCK:
        return message.model_copy(update={"content": [*head, {**last, **cache_mark}]})
    return message


def _text_block(text: str, cache_mark: Mapping[str, object] | None) -> dict[str, object]:
    return {"type": TEXT_BLOCK, "text": text, **(cache_mark or {})}


def _tool_calls_of(message: AssistantMessage) -> list[LangChainToolCall]:
    return [
        tool_call(name=call.name, args=dict(call.arguments), id=call.id)
        for call in message.tool_calls
    ]
