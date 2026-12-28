"""The checks of each call before it runs, and what the model reads when a call fails.

A call of a tool that does not exist, or with arguments that break its schema or are no JSON, gets
an error in the words of the loop. A field that holds a list or an object written as a JSON string,
as some models write them, is read as that list or object, and the call is checked as read. A
`ToolError` of the tool becomes its result, so that the model corrects the call; any other error
ends the loop and reaches its caller. Every call is traced with what the model read.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, override

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import AIMessage, ToolMessage
from pydantic import BaseModel, ValidationError

from khoailanggraph.shared.agents.loop_state import LoopState
from khoailanggraph.shared.agents.tools import (
    ToolError,
    ToolErrorCode,
    failed_result,
    failure_code,
)
from khoailanggraph.shared.agents.validation_issues import issues_of
from khoailanggraph.shared.observability.genai import tool_call
from khoailanggraph.shared.types.validation_issue import ValidationIssue

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from langchain.agents.middleware import ToolCallRequest
    from langgraph.runtime import Runtime
    from langgraph.types import Command

    from khoailanggraph.shared.agents.tools import AgentTool

# Why a call is refused when the model wrote arguments that are no JSON and gave no reason.
NO_JSON = "the arguments are not valid JSON"

# What the model reads of arguments that break the schema; given what is wrong.
type Refusal = Callable[[Sequence[ValidationIssue]], str]


class ToolCallChecks(AgentMiddleware[LoopState, None, BaseModel]):
    """Checks each call, turns the errors of a tool into results, and traces every call.

    `refused` words what is wrong with the arguments; `unknown_tool` words a call of a tool that
    does not exist, given the names of the tools there are."""

    state_schema = LoopState

    def __init__(
        self,
        tools: Mapping[str, AgentTool],
        refused: Refusal,
        unknown_tool: Callable[[Sequence[str]], str],
    ) -> None:
        super().__init__()
        self._tools = tools
        self._refused = refused
        self._unknown_tool = unknown_tool

    @override
    @hook_config(can_jump_to=["model"])
    def after_model(self, state: LoopState, runtime: Runtime[None]) -> dict[str, object] | None:
        """Refuse the calls whose arguments are no JSON. When the turn has no other call, the
        model is asked again, since it meant to call a tool."""
        del runtime
        model_message = state["messages"][-1]
        if not isinstance(model_message, AIMessage) or not model_message.invalid_tool_calls:
            return None
        refusals = [
            failed_result(call, self._refusal([ValidationIssue(reason=call["error"] or NO_JSON)]))
            for call in model_message.invalid_tool_calls
        ]
        if model_message.tool_calls:
            return {"messages": refusals}
        return {"messages": refusals, "jump_to": "model"}

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """Run the call when it passes the checks, inside its span."""
        call = tool_request.tool_call
        with tool_call(call["name"], call["args"]) as traced:
            result = self._checked(tool_request, handler)
            if isinstance(result, ToolMessage):
                traced.result(result.text)
                code = failure_code(result)
                if code is not None:
                    traced.set({"error.type": str(code)})
            return result

    def _checked(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        call = tool_request.tool_call
        tool = self._tools.get(call["name"])
        if tool is None:
            unknown = self._unknown_tool(list(self._tools))
            return failed_result(call, ToolError(ToolErrorCode.NOT_FOUND, unknown))
        try:
            tool.arguments.model_validate(call["args"])
        except ValidationError as error:
            decoded = _decoded_json_strings(call["args"])
            if decoded is None:
                return failed_result(call, self._refusal(issues_of(error)))
            # The model reads what is wrong inside the list or object, not only that it is a string.
            try:
                tool.arguments.model_validate(decoded)
            except ValidationError as decoded_error:
                return failed_result(call, self._refusal(issues_of(decoded_error)))
            tool_request = tool_request.override(tool_call={**call, "args": decoded})
        try:
            return handler(tool_request)
        except ToolError as error:
            return failed_result(call, error)

    def _refusal(self, issues: Sequence[ValidationIssue]) -> ToolError:
        return ToolError(ToolErrorCode.INVALID_ARGUMENT, self._refused(issues))


# The first character of a string that may hold a JSON list or object.
_JSON_STARTS = ("[", "{")


def _decoded_json_strings(arguments: Mapping[str, object]) -> dict[str, object] | None:
    """The arguments with each string that holds a JSON list or object read as that value; None
    when no string does."""
    decoded: dict[str, object] = {}
    changed = False
    for name, value in arguments.items():
        if isinstance(value, str) and value.lstrip().startswith(_JSON_STARTS):
            try:
                parsed = json.loads(value)
            except ValueError:
                parsed = value
            if isinstance(parsed, (list, dict)):
                decoded[name], changed = parsed, True
                continue
        decoded[name] = value
    return decoded if changed else None
