"""The messages of the app as the agent of LangChain keeps them, and the other way around.

The agent loop runs on LangChain, so its conversation is made of the messages of LangChain; the
model client takes the messages of the app. The stable start of a system or user message, which a
provider that caches only up to a mark needs, travels in the extra fields of the message.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.messages.tool import invalid_tool_call, tool_call

from khoailanggraph.shared.agents.chat_messages import (
    AssistantMessage,
    ToolCall,
    ToolResult,
    UnreadableToolCall,
    UserMessage,
)
from khoailanggraph.shared.agents.chat_messages import SystemMessage as AppSystemMessage

if TYPE_CHECKING:
    from collections.abc import Sequence

    from langchain_core.messages import AnyMessage, InvalidToolCall
    from langchain_core.messages import ToolCall as LibraryToolCall

    from khoailanggraph.shared.agents.chat_messages import ChatMessage

# The extra field of a system or user message that keeps the length of its stable start.
STABLE_PREFIX_KEY = "stable_prefix_chars"
# The status of the result of a call, as LangChain names it.
FAILED_STATUS = "error"
DONE_STATUS = "success"


def library_messages(messages: Sequence[ChatMessage]) -> list[AnyMessage]:
    """The messages of the app as the agent keeps them."""
    return [_library_message(message) for message in messages]


def app_messages(messages: Sequence[BaseMessage]) -> list[ChatMessage]:
    """The messages of the agent as the model client takes them."""
    return [_app_message(message) for message in messages]


def assistant_message(reply: AIMessage) -> AssistantMessage:
    """A message of the model in the words of the app; it keeps the message it came from."""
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


def ai_message(message: AssistantMessage) -> AIMessage:
    """A message of the model as LangChain keeps it: the one it came from, when it has one."""
    if isinstance(message.provider_message, AIMessage):
        return message.provider_message
    calls: list[LibraryToolCall] = [
        tool_call(name=call.name, args=dict(call.arguments), id=call.id)
        for call in message.tool_calls
    ]
    unreadable: list[InvalidToolCall] = [
        invalid_tool_call(id=call.id, error=call.error) for call in message.unreadable_tool_calls
    ]
    return AIMessage(content=message.text, tool_calls=calls, invalid_tool_calls=unreadable)


def _library_message(message: ChatMessage) -> AnyMessage:
    match message:
        case AppSystemMessage(text=text, stable_prefix_chars=stable):
            return SystemMessage(content=text, additional_kwargs={STABLE_PREFIX_KEY: stable})
        case UserMessage(text=text, stable_prefix_chars=stable):
            return HumanMessage(content=text, additional_kwargs={STABLE_PREFIX_KEY: stable})
        case AssistantMessage():
            return ai_message(message)
        case ToolResult():
            status = FAILED_STATUS if message.failed else DONE_STATUS
            return ToolMessage(content=message.text, tool_call_id=message.call_id, status=status)


def _app_message(message: BaseMessage) -> ChatMessage:
    match message:
        case SystemMessage():
            return AppSystemMessage(message.text, _stable_prefix_of(message))
        case HumanMessage():
            return UserMessage(message.text, _stable_prefix_of(message))
        case AIMessage():
            return assistant_message(message)
        case ToolMessage():
            failed = message.status == FAILED_STATUS
            return ToolResult(call_id=message.tool_call_id, text=message.text, failed=failed)
    msg = f"the agent holds a message of a kind that the app does not know: {message.type}"
    raise TypeError(msg)


def _stable_prefix_of(message: BaseMessage) -> int:
    stable = message.additional_kwargs.get(STABLE_PREFIX_KEY, 0)
    return stable if isinstance(stable, int) else 0
