"""The messages of a conversation with a model, in the words of the app, whichever library calls
the model.

A caller writes the instructions as a `SystemMessage` and what it asks as a `UserMessage`; the
model answers with an `AssistantMessage`, which may call tools; the result of each call goes back as
a `ToolResult`. The model access translates these to the messages of its library and back, so that
no caller depends on that library.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping


@dataclass(frozen=True, slots=True)
class SystemMessage:
    """The instructions of the conversation.

    `stable_prefix_chars` is how many characters at the start of `text` stay the same from call to
    call. A provider that caches only up to a mark puts the mark there; 0 asks for no mark."""

    text: str
    stable_prefix_chars: int = 0


@dataclass(frozen=True, slots=True)
class UserMessage:
    """What the app asks or tells the model; `stable_prefix_chars` as in `SystemMessage`."""

    text: str
    stable_prefix_chars: int = 0


@dataclass(frozen=True, slots=True)
class ToolCall:
    """A call of a tool that the model wrote, with its arguments read from JSON."""

    id: str
    name: str
    arguments: Mapping[str, object]


@dataclass(frozen=True, slots=True)
class UnreadableToolCall:
    """A call of a tool whose arguments are no JSON that can be read, and why."""

    id: str
    error: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class AssistantMessage:
    """A message of the model: its text and the tools it calls.

    `provider_message` is the message as the library of the model access gave it, or None for a
    message that the app wrote. The model access sends it back unchanged in the next turns, so that
    what the app does not model, such as the reasoning of the model and its signature, stays in the
    conversation; no caller reads it.
    """

    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    unreadable_tool_calls: tuple[UnreadableToolCall, ...] = ()
    provider_message: object = field(default=None, compare=False, repr=False)


@dataclass(frozen=True, slots=True, kw_only=True)
class ToolResult:
    """What a call of a tool gave, for the model to read; `failed` when the call did not work."""

    call_id: str
    text: str
    failed: bool = False


type ChatMessage = SystemMessage | UserMessage | AssistantMessage | ToolResult
