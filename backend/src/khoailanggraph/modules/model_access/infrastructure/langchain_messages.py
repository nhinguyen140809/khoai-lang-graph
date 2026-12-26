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
    from collections.abc import Sequence

    from langchain_core.messages import ToolCall as LangChainToolCall

    from khoailanggraph.shared.agents.chat_messages import ChatMessage

# The status of the result of a call that failed, as LangChain names it.
FAILED_STATUS = "error"
DONE_STATUS = "success"


def langchain_messages(messages: Sequence[ChatMessage]) -> list[BaseMessage]:
    """The messages of the app as LangChain sends them."""
    return [_langchain_message(message) for message in messages]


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


def _tool_calls_of(message: AssistantMessage) -> list[LangChainToolCall]:
    return [
        tool_call(name=call.name, args=dict(call.arguments), id=call.id)
        for call in message.tool_calls
    ]
