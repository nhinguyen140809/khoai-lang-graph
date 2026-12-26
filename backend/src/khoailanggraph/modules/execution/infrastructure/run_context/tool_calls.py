"""One call of a tool of a run: traced, and ended when it takes too long."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.domain import messages
from khoailanggraph.modules.execution.infrastructure.run_context.time_limit import call_within
from khoailanggraph.modules.workflow import RunLimitError
from khoailanggraph.shared.observability.genai import tool_call
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from datetime import timedelta


def call_tool[R](
    name: str, arguments: Mapping[str, object], limit: timedelta, call: Callable[[], R]
) -> R:
    """The result of the call; `RunLimitError` when it takes longer than the limit."""
    seconds = limit.total_seconds()
    with tool_call(name, arguments) as traced:
        try:
            result = call_within(seconds, call)
        except TimeoutError:
            msg = messages.TOOL_TOO_LONG.format(tool=name, seconds=seconds)
            raise RunLimitError(ErrorCode.TIMEOUT, msg) from None
        traced.result(result)
        return result
