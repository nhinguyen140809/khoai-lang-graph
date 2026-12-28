"""How long a loop may go on: how many times the model is asked, and how many calls run.

A call counts when it ran and worked; a call that hands in the work, or of a tool that is not
counted, never counts. Once no calls are left, a loop that has a tool to hand in the work goes on so
that the model can still hand it in; a loop without one ends. In its last turn, and once no calls
are left, the model is given only the tools that hand in the work and those that are not counted, so
that it hands it in rather than spend the turn on another call; a loop without such a tool gets no
tool then, and the model answers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import HumanMessage
from pydantic import BaseModel

from khoailanggraph.shared.agents.loop_state import (
    LoopState,
    StopReason,
    calls_made,
    last_turn,
    turns_of,
)
from khoailanggraph.shared.agents.middleware.call_order import in_running_order
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from langchain.agents.middleware import ModelRequest, ModelResponse, ToolCallRequest
    from langchain_core.messages import AIMessage, ToolMessage
    from langgraph.runtime import Runtime
    from langgraph.types import Command

    from khoailanggraph.shared.agents.tools import AgentTool


class AgentLimits(AgentMiddleware[LoopState, None, BaseModel]):
    """Holds a loop to `max_turns` and `max_tool_calls`.

    `no_calls_left` is what a call over the limit gets; `last_turn`, when given, is said to the
    model before its last turn."""

    state_schema = LoopState

    def __init__(
        self,
        tools: Mapping[str, AgentTool],
        max_turns: int,
        max_tool_calls: int,
        no_calls_left: str,
        last_turn: str | None = None,
    ) -> None:
        super().__init__()
        self._tools = tools
        self._max_turns = max_turns
        self._max_tool_calls = max_tool_calls
        self._no_calls_left = no_calls_left
        self._last_turn = last_turn
        self._hand_ins = {name for name, tool in tools.items() if tool.ends_loop}
        # The tools whose calls never count: those that hand in the work and those not counted.
        self._free = self._hand_ins | {name for name, tool in tools.items() if not tool.counted}

    @override
    @hook_config(can_jump_to=["end"])
    def before_model(self, state: LoopState, runtime: Runtime[None]) -> dict[str, object] | None:
        """End the loop at a limit, and warn the model before its last turn."""
        del runtime
        messages = state["messages"]
        turns = turns_of(messages)
        if turns >= self._max_turns:
            return {"jump_to": "end", "stop_reason": StopReason.MAX_TURNS}
        spent = calls_made(messages, self._free) >= self._max_tool_calls
        if spent and not self._hand_ins:
            return {"jump_to": "end", "stop_reason": StopReason.MAX_TOOL_CALLS}
        if turns == self._max_turns - 1 and self._last_turn is not None:
            return {"messages": [HumanMessage(self._last_turn)]}
        return None

    @override
    def wrap_model_call(
        self,
        model_request: ModelRequest[None],
        handler: Callable[[ModelRequest[None]], ModelResponse[BaseModel]],
    ) -> ModelResponse[BaseModel] | AIMessage:
        """Ask the model with only the tools that hand in the work, in its last turn and once no
        calls are left."""
        messages = model_request.state["messages"]
        last = turns_of(messages) >= self._max_turns - 1
        spent = calls_made(messages, self._free) >= self._max_tool_calls
        if not (last or spent):
            return handler(model_request)
        free = [tool for tool in model_request.tools if _name_of(tool) in self._free]
        return handler(model_request.override(tools=free))

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """Run the call when the calls before it in the turn leave one for it. In the last turn
        only the tools that the model was given run: a model may still call a tool that it saw in
        an earlier turn, and the loop ends before it reads what that call did."""
        if tool_request.tool_call["name"] in self._free:
            return handler(tool_request)
        in_last_turn = turns_of(tool_request.state["messages"]) >= self._max_turns
        if not in_last_turn and self._calls_left(tool_request) > 0:
            return handler(tool_request)
        raise ToolError(ToolErrorCode.LIMIT_REACHED, self._no_calls_left)

    def _calls_left(self, tool_request: ToolCallRequest) -> int:
        """The calls left for this one: those left when the turn began, less the calls written
        before it in the turn."""
        messages = tool_request.state["messages"]
        model_message, _ = last_turn(messages)
        ordered = (
            [] if model_message is None else in_running_order(model_message.tool_calls, self._tools)
        )
        counted = [call["id"] for call in ordered if call["name"] not in self._free]
        before = (
            counted.index(tool_request.tool_call["id"])
            if tool_request.tool_call["id"] in counted
            else 0
        )
        return self._max_tool_calls - calls_made(messages, self._free) - before


def _name_of(tool: object) -> str | None:
    """The name of a tool of a request, which is a tool of LangChain or a schema as a mapping."""
    name = getattr(tool, "name", None)
    return name if isinstance(name, str) else None
