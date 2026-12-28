"""How the model hands in its work: with a tool that ends the loop.

The work is taken once, and only when every other call of its turn worked, since the model has to
correct a failed call first. The work that was taken goes into the state of the loop, and the loop
ends before the model is asked again.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain_core.messages import ToolMessage
from langgraph.types import Command
from pydantic import BaseModel

from khoailanggraph.shared.agents.library_messages import DONE_STATUS, FAILED_STATUS
from khoailanggraph.shared.agents.loop_state import LoopState, StopReason, last_turn
from khoailanggraph.shared.agents.middleware.call_order import TurnCalls, in_running_order
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode, failed_result

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from langchain.agents.middleware import ToolCallRequest
    from langchain_core.messages import ToolCall as LibraryToolCall
    from langgraph.runtime import Runtime

    from khoailanggraph.shared.agents.tools import AgentTool


class HandIn(AgentMiddleware[LoopState, None, BaseModel]):
    """Takes the work that a tool that ends the loop accepts, and ends the loop with it.

    `after_errors` is what the model reads when another call of the same turn failed; `again` when
    the work was already taken."""

    state_schema = LoopState

    def __init__(
        self, tools: Mapping[str, AgentTool], calls: TurnCalls, after_errors: str, again: str
    ) -> None:
        super().__init__()
        self._tools = tools
        self._calls = calls
        self._after_errors = after_errors
        self._again = again

    @override
    @hook_config(can_jump_to=["end"])
    def before_model(self, state: LoopState, runtime: Runtime[None]) -> dict[str, object] | None:
        """End the loop once the work is taken."""
        del runtime
        if state.get("handed_in") is None:
            return None
        return {"jump_to": "end", "stop_reason": StopReason.FINISHED}

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """Run a call that hands in the work when the rest of its turn allows it."""
        call = tool_request.tool_call
        tool = self._tools.get(call["name"])
        if tool is None or not tool.ends_loop:
            return handler(tool_request)
        refusal = self._refusal(tool_request)
        if refusal is not None:
            return failed_result(call, ToolError(ToolErrorCode.RULE_VIOLATION, refusal))
        result = handler(tool_request)
        if not isinstance(result, ToolMessage) or result.status != DONE_STATUS:
            return result
        if not isinstance(result.artifact, BaseModel):
            msg = "a tool that ends the loop gave back no work"
            raise TypeError(msg)
        return Command(update={"messages": [result], "handed_in": result.artifact})

    def _refusal(self, tool_request: ToolCallRequest) -> str | None:
        """Why the work of this call is not taken, or None when it may be."""
        model_message, results = last_turn(tool_request.state["messages"])
        if tool_request.state.get("handed_in") is not None or model_message is None:
            return self._again
        ordered = in_running_order(model_message.tool_calls, self._tools)
        call_id = tool_request.tool_call["id"]
        before = ordered[: _position(ordered, call_id)]
        earlier_hand_ins = [call["id"] or "" for call in before if self._ends_loop(call["name"])]
        if any(not self._calls.failed([hand_in]) for hand_in in earlier_hand_ins):
            return self._again
        others = [call["id"] or "" for call in before if not self._ends_loop(call["name"])]
        refused_unread = any(result.status == FAILED_STATUS for result in results)
        if refused_unread or self._calls.failed(others):
            return self._after_errors
        return None

    def _ends_loop(self, name: str) -> bool:
        tool = self._tools.get(name)
        return tool is not None and tool.ends_loop


def _position(ordered: Sequence[LibraryToolCall], call_id: str | None) -> int:
    return next(index for index, call in enumerate(ordered) if call["id"] == call_id)
