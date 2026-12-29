"""A call of a tool by the name that the model gave."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.observability.genai import tool_call

from .reads import known_tools

if TYPE_CHECKING:
    from collections.abc import Mapping

    from pydantic import JsonValue

    from .registry import ToolContext


async def run_tool(name: str, ctx: ToolContext, arguments: Mapping[str, JsonValue]) -> str:
    """Run one tool by the name the model gave. An unknown name reads nothing."""
    with tool_call(name, dict(arguments)) as call:
        tool = known_tools().get(name)
        answer = (
            f"There is no tool called {name}." if tool is None else await tool.run(ctx, arguments)
        )
        call.result(answer)
        return answer
