"""The baselines that the harness writes itself, and the backlog generator they share.

No baseline writes a backlog of user stories, so the requirements of every baseline go to one
generator that receives only the scenario and these requirements (evaluation plan, Section 7).
"""

from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from khoailanggraph.llm.factory import get_chat_model, reset_model_cache
from khoailanggraph.llm.usage import UsageHandler

from .runner import UsageMeter
from .scenarios import Scenario

# The attempts the workflow gives a reply that cannot be read.
ATTEMPTS = 3
Priority = Literal["must", "should", "could", "wont"]


class Requirement(BaseModel):
    title: str
    statement: str
    type: Literal["functional", "non_functional", "constraint"]
    priority: Priority
    acceptance_criteria: list[str] = Field(default_factory=list)


class Requirements(BaseModel):
    requirements: list[Requirement]


class Story(BaseModel):
    title: str
    as_a: str
    i_want: str
    so_that: str
    priority: Priority
    acceptance_criteria: list[str] = Field(description="Each in Given/When/Then form")


class Backlog(BaseModel):
    stories: list[Story]


def _ask[T: BaseModel](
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


def _zero_shot(scenario: Scenario, model: str, meter: UsageMeter) -> Requirements:
    return _ask(
        "zero_shot",
        model,
        meter,
        Requirements,
        "Write the software requirements of the product that the user describes. Follow the "
        "rules that the description states. Return every requirement as its own item of the list: "
        "one item states one requirement, never a summary of the product or of a whole document.",
        scenario.brief,
    )


METHODS = {"zero_shot": _zero_shot}


def run_baseline(
    method: str, scenario: Scenario, *, model: str, max_cost_usd: float | None
) -> dict[str, Any]:
    """The record of one run of a baseline, with its package."""
    reset_model_cache()
    meter = UsageMeter(max_cost_usd)
    started = time.monotonic()
    package: dict[str, Any] | None = None
    error: str | None = None
    try:
        written = METHODS[method](scenario, model, meter)
        backlog = _ask(
            "shared_backlog",
            model,
            meter,
            Backlog,
            "Write the product backlog of user stories for the requirements. Use only the "
            "scenario and these requirements. Every requirement is covered by at least one story.",
            f"{scenario.brief}\n\nRequirements:\n{written.model_dump_json()}",
        )
        package = {
            "requirements": written.model_dump()["requirements"],
            "stories": backlog.model_dump()["stories"],
            "personas": [],
            "interviews": {},
        }
    except Exception as exc:  # a failed run is a result of the evaluation
        error = f"{type(exc).__name__}: {exc}"
    return {
        "status": "failed" if error else "succeeded",
        "error": error,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "model": model,
        **meter.record(),
        "package": package,
    }
