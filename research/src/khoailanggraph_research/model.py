"""Calls of a model: the count of what they used, the cost limit, and one structured answer.

Every part that calls a model (the methods and the judge) depends on this module only.
"""

from __future__ import annotations

import time
from typing import Any

from pydantic import BaseModel

from khoailanggraph.agents.requirements_engineering.ports import RunLimitError
from khoailanggraph.llm.factory import get_chat_model
from khoailanggraph.llm.usage import Usage, UsageHandler, add_usage, zero_usage

# The attempts the workflow gives a reply that cannot be read.
ATTEMPTS = 3


class UsageMeter:
    """Counts what each agent role used and stops a run at its cost limit."""

    def __init__(self, max_cost_usd: float | None) -> None:
        self.max_cost_usd = max_cost_usd
        self.total = zero_usage()
        self.roles: dict[str, Usage] = {}
        self.calls: dict[str, int] = {}

    def before_call(self, role: str) -> None:
        if self.max_cost_usd is not None and self.total["cost_usd"] >= self.max_cost_usd:
            msg = f"The run reached its cost limit of {self.max_cost_usd} US dollars."
            raise RunLimitError("cost_limit_exceeded", msg)

    def record_text(self, role: str, text: str) -> None:
        pass

    def record_call(self, role: str, model_id: str, usage: Usage) -> None:
        self.total = add_usage(self.total, usage)
        self.roles[role] = add_usage(self.roles.get(role, zero_usage()), usage)
        self.calls[role] = self.calls.get(role, 0) + 1

    def record(self) -> dict[str, Any]:
        return {"usage": self.total, "usage_by_role": self.roles, "calls_by_role": self.calls}


def ask[T: BaseModel](
    role: str, model: str, meter: UsageMeter, schema: type[T], system: str, user: str
) -> T:
    chat = get_chat_model(role, {"configurable": {"models": {role: model}}})
    for attempt in range(1, ATTEMPTS + 1):
        meter.before_call(role)
        handler = UsageHandler()
        started = time.monotonic()
        try:
            answer = chat.with_structured_output(schema).invoke(
                [("system", system), ("user", user)], config={"callbacks": [handler]}
            )
            if not isinstance(answer, schema):
                msg = f"{role} returned no {schema.__name__}"
                raise TypeError(msg)
            return answer
        except Exception:  # a cut or unreadable reply, tried again as the workflow does
            if attempt == ATTEMPTS:
                raise
        finally:
            elapsed = int((time.monotonic() - started) * 1000)
            meter.record_call(role, model, handler.usage(model, elapsed))
    msg = "unreachable"
    raise AssertionError(msg)
