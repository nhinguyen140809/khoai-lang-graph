"""The answers of the model and the results of the recorded tools of a loop, kept so that a rerun of
its step takes them back instead of calling again.

A loop keeps no state of its own between the turns of a step once its process stops, so a step that
reruns asks the model again from its first turn. With a `CallStore`, each answer is kept under a key
of the request that it answered: the system prompt, the conversation without the random ids of its
messages, and the names of the tools. The model is not part of the key: a store holds the calls of
one step, whose model is set for its run. A rerun of the same step sends the same requests while it
takes the answers back, so it calls the model only for the turns that the step had not reached.
A recorded tool reads data that may change meanwhile, or calls an outside service; its results are
kept under the call that asked for them. The calls of the other tools run again: they only change
the work of the step, which a rerun begins again.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING, Protocol, override

from langchain.agents.middleware import AgentMiddleware, ModelResponse
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    ToolMessage,
    messages_from_dict,
    messages_to_dict,
)
from pydantic import BaseModel

from khoailanggraph.shared.agents.chat_messages import AssistantMessage
from khoailanggraph.shared.agents.library_messages import FAILED_STATUS, ai_message, app_messages
from khoailanggraph.shared.agents.loop_state import LoopState

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from langchain.agents.middleware import ModelRequest, ToolCallRequest
    from langgraph.types import Command

    from khoailanggraph.shared.agents.tools import AgentTool

# What the key of a request of the model holds, besides its conversation.
SYSTEM_PART = "system"
TOOLS_PART = "tools"
MESSAGES_PART = "messages"
# What the key of a call of a recorded tool holds.
TOOL_PART = "tool"
CALL_ID_PART = "call_id"
ARGUMENTS_PART = "arguments"
# The messages of the conversation before the call: a call with the same arguments later in the
# step may read what the step wrote since.
POSITION_PART = "position"
# The fields of a kept tool result.
CONTENT_FIELD = "content"
STATUS_FIELD = "status"


class CallStore(Protocol):
    """The results of the calls of the step that runs now, as text, each under the key of its
    call. A store keeps them until the step ends."""

    def kept_result(self, call_key: str) -> str | None:
        """The result kept under the key, or None when the step made no such call before."""
        ...

    def keep_result(self, call_key: str, result: str) -> None:
        """Keep the result of a call under its key."""
        ...


def call_key(parts: Mapping[str, object]) -> str:
    """The key of a call made of the parts that tell it apart, the same in every process."""
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def encode_assistant_message(message: AssistantMessage) -> str:
    """An answer of the model as text that a store keeps."""
    return _encode_messages([ai_message(message)])


def decode_assistant_message(text: str) -> AssistantMessage:
    """An answer of the model that a store kept."""
    (message,) = app_messages(_decode_messages(text))
    if not isinstance(message, AssistantMessage):
        msg = "the kept answer is not an answer of the model"
        raise TypeError(msg)
    return message


def replayed_call[R](
    calls: CallStore | None,
    parts: Mapping[str, object],
    call: Callable[[], R],
    encode: Callable[[R], str],
    decode: Callable[[str], R],
) -> R:
    """The result of `call`, taken back from `calls` when the step made it before, else made now
    and kept. Without a store, the call simply runs."""
    if calls is None:
        return call()
    key = call_key(parts)
    kept = calls.kept_result(key)
    if kept is not None:
        return decode(kept)
    result = call()
    calls.keep_result(key, encode(result))
    return result


class Replay(AgentMiddleware[LoopState, None, BaseModel]):
    """Takes back the answers of the model and the results of the recorded tools that the step
    kept, and keeps those that it gets now. It goes innermost, so that the key holds the request
    as the other middleware left it."""

    state_schema = LoopState

    def __init__(self, tools: Mapping[str, AgentTool], calls: CallStore) -> None:
        super().__init__()
        self._tools = tools
        self._calls = calls

    @override
    def wrap_model_call(
        self,
        model_request: ModelRequest[None],
        handler: Callable[[ModelRequest[None]], ModelResponse[BaseModel]],
    ) -> ModelResponse[BaseModel] | AIMessage:
        """The answer kept for the same request, else the answer of the model, kept."""
        system = model_request.system_message
        parts = {
            SYSTEM_PART: None if system is None else system.content,
            TOOLS_PART: sorted(_tool_name(tool) for tool in model_request.tools),
            MESSAGES_PART: [_message_part(message) for message in model_request.messages],
        }

        def asked() -> list[BaseMessage]:
            return _answer_messages(handler(model_request))

        messages = replayed_call(self._calls, parts, asked, _encode_messages, _decode_messages)
        return ModelResponse(result=messages)

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """The result kept for the same call of a recorded tool, else its result now, kept."""
        tool_call = tool_request.tool_call
        tool = self._tools.get(tool_call["name"])
        if tool is None or not tool.recorded:
            return handler(tool_request)
        key = call_key(
            {
                TOOL_PART: tool.name,
                CALL_ID_PART: tool_call["id"],
                ARGUMENTS_PART: tool_call["args"],
                POSITION_PART: len(tool_request.state["messages"]),
            }
        )
        kept = self._calls.kept_result(key)
        if kept is not None:
            fields = json.loads(kept)
            return ToolMessage(
                content=fields[CONTENT_FIELD],
                tool_call_id=tool_call["id"],
                name=tool.name,
                status=fields[STATUS_FIELD],
                artifact=tool.arguments.model_validate(tool_call["args"]),
            )
        result = handler(tool_request)
        if isinstance(result, ToolMessage) and result.status != FAILED_STATUS:
            kept_fields = {CONTENT_FIELD: result.content, STATUS_FIELD: result.status}
            self._calls.keep_result(key, json.dumps(kept_fields, ensure_ascii=False))
        return result


def _tool_name(tool: object) -> str:
    name = getattr(tool, "name", None)
    return name if isinstance(name, str) else str(tool)


def _message_part(message: BaseMessage) -> dict[str, object]:
    """What a message adds to the key: all but its id, which differs at each run."""
    part: dict[str, object] = {"type": message.type, CONTENT_FIELD: message.content}
    if isinstance(message, AIMessage):
        part["tool_calls"] = [
            {"name": call["name"], "args": call["args"], "id": call["id"]}
            for call in message.tool_calls
        ]
    if isinstance(message, ToolMessage):
        part["tool_call_id"] = message.tool_call_id
        part[STATUS_FIELD] = message.status
    return part


def _answer_messages(response: ModelResponse[BaseModel] | AIMessage) -> list[BaseMessage]:
    return [response] if isinstance(response, AIMessage) else list(response.result)


def _encode_messages(messages: list[BaseMessage]) -> str:
    return json.dumps(messages_to_dict(messages), ensure_ascii=False, default=str)


def _decode_messages(text: str) -> list[BaseMessage]:
    return messages_from_dict(json.loads(text))
