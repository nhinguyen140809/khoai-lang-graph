"""A call that asks the user runs only when it is the one call of its turn.

Asking stops the run until the user answers, and the answer runs the step again from its start.
The other calls of the same turn would then run a second time, and their results may make the
question needless. So a call of a tool that asks, beside other calls, is refused with words that
tell the model to make the other calls first and to ask in a turn of its own.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, override

from langchain.agents.middleware import AgentMiddleware
from pydantic import BaseModel

from khoailanggraph.shared.agents.loop_state import LoopState, last_turn
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode, failed_result

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from langchain.agents.middleware import ToolCallRequest
    from langchain_core.messages import ToolMessage
    from langgraph.types import Command

    from khoailanggraph.shared.agents.tools import AgentTool


class AskAlone(AgentMiddleware[LoopState, None, BaseModel]):
    """Refuses a call of a tool that asks the user when its turn has other calls; `refused` is
    what the model reads then."""

    state_schema = LoopState

    def __init__(self, tools: Mapping[str, AgentTool], refused: str) -> None:
        super().__init__()
        self._tools = tools
        self._refused = refused

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """Run a call that asks only when it is the one call of its turn."""
        call = tool_request.tool_call
        tool = self._tools.get(call["name"])
        if tool is None or not tool.alone:
            return handler(tool_request)
        model_message, _ = last_turn(tool_request.state["messages"])
        if model_message is not None and len(model_message.tool_calls) > 1:
            return failed_result(call, ToolError(ToolErrorCode.RULE_VIOLATION, self._refused))
        return handler(tool_request)
