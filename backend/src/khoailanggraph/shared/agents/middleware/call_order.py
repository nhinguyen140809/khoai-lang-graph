"""The order in which the calls of one turn run.

The agent of LangChain runs every call of a turn at once, each in a thread of its own. Reads of
parallel tools may: they change nothing and share nothing. A write must see what the calls written
before it did, and a read must see the writes written before it, so that a link finds the item that
the same turn writes first. The calls of tools that are not parallel run one after the other, since
they may share something that one thread at a time may use. A call that hands in the work runs after
every other call of its turn, so that it sees all of them and is refused when one failed.
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, override

from langchain.agents.middleware import AgentMiddleware
from langchain_core.messages import ToolMessage
from pydantic import BaseModel

from khoailanggraph.shared.agents.loop_state import LoopState, last_turn
from khoailanggraph.shared.agents.tools import ToolAccess, ToolErrorCode, failure_code

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable, Mapping, Sequence

    from langchain.agents.middleware import ToolCallRequest
    from langchain_core.messages import ToolCall as LibraryToolCall
    from langgraph.types import Command

    from khoailanggraph.shared.agents.tools import AgentTool


class TurnCalls:
    """The calls of one loop that ran, and those that failed; the calls of a turn run in threads of
    their own, so every change holds a lock."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._done: dict[str, threading.Event] = {}
        self._failed: set[str] = set()

    def wait_for(self, call_ids: Iterable[str]) -> None:
        """Return once every call of `call_ids` ran."""
        for call_id in call_ids:
            self._event(call_id).wait()

    def finish(self, call_id: str, *, failed: bool) -> None:
        """Mark the call as run, and as failed when it did."""
        with self._lock:
            if failed:
                self._failed.add(call_id)
        self._event(call_id).set()

    def failed(self, call_ids: Iterable[str]) -> bool:
        """Whether one of the calls failed in a way that the model has to correct."""
        with self._lock:
            return any(call_id in self._failed for call_id in call_ids)

    def _event(self, call_id: str) -> threading.Event:
        with self._lock:
            return self._done.setdefault(call_id, threading.Event())


def in_running_order(
    calls: Sequence[LibraryToolCall], tools: Mapping[str, AgentTool]
) -> list[LibraryToolCall]:
    """The calls of a turn in the order they run: as written, those that hand in the work last."""
    return sorted(calls, key=lambda call: _ends_loop(tools, call["name"]))


class WrittenOrder(AgentMiddleware[LoopState, None, BaseModel]):
    """Makes each call of a turn wait for the calls before it that it must see."""

    state_schema = LoopState

    def __init__(self, tools: Mapping[str, AgentTool], calls: TurnCalls) -> None:
        super().__init__()
        self._tools = tools
        self._calls = calls

    @override
    def wrap_tool_call(
        self,
        tool_request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command[object]],
    ) -> ToolMessage | Command[object]:
        """Run the call once the calls it waits for ran, and mark it as run."""
        call_id = tool_request.tool_call["id"] or ""
        failed = True
        try:
            self._calls.wait_for(self._waited_for(tool_request))
            result = handler(tool_request)
            failed = _failed(result)
            return result
        finally:
            self._calls.finish(call_id, failed=failed)

    def _waited_for(self, tool_request: ToolCallRequest) -> list[str]:
        model_message, _ = last_turn(tool_request.state["messages"])
        if model_message is None:
            return []
        ordered = in_running_order(model_message.tool_calls, self._tools)
        position = next(
            index
            for index, call in enumerate(ordered)
            if call["id"] == tool_request.tool_call["id"]
        )
        name = ordered[position]["name"]
        return [call["id"] or "" for call in ordered[:position] if self._waits(name, call["name"])]

    def _waits(self, name: str, earlier: str) -> bool:
        """Whether a call of `name` waits for an earlier call of `earlier` in its turn."""
        if self._writes(name) or self._writes(earlier):
            return True
        return not (self._parallel(name) and self._parallel(earlier))

    def _writes(self, name: str) -> bool:
        tool = self._tools.get(name)
        return tool is not None and (tool.access is ToolAccess.WRITE or tool.ends_loop)

    def _parallel(self, name: str) -> bool:
        tool = self._tools.get(name)
        return tool is not None and tool.parallel


def _ends_loop(tools: Mapping[str, AgentTool], name: str) -> bool:
    tool = tools.get(name)
    return tool is not None and tool.ends_loop


def _failed(result: ToolMessage | Command[object]) -> bool:
    """A call failed when the model has to correct it; a call refused only because no calls are
    left would be right with calls left."""
    if not isinstance(result, ToolMessage):
        return False
    code = failure_code(result)
    return code is not None and code is not ToolErrorCode.LIMIT_REACHED
