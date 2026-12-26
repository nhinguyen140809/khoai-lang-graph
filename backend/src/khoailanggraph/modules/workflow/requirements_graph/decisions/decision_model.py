"""What a decision model answers for the questions of one gate point, and the port that every
provider of decisions implements."""

from __future__ import annotations

import time
from typing import (
    TYPE_CHECKING,
    Protocol,
    runtime_checkable,
)

from pydantic import BaseModel

from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
    DecisionValue,
)
from khoailanggraph.shared.time.clock import MILLISECONDS_PER_SECOND

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
        DecisionSpec,
    )


class DecisionAnswer(BaseModel):
    """The decision model's answer for one spec."""

    name: str
    value: DecisionValue | None = None
    probability: float | None = None
    confidence: float | None = None


class DecisionResult(BaseModel):
    """A batch of answers from one decision-model call."""

    decision_id: str
    provider: str
    calibrated: bool
    answers: dict[str, DecisionAnswer]
    latency_ms: float
    fallback_used: bool = False
    error: str | None = None

    def answer(self, name: str) -> DecisionAnswer:  # noqa: D102 - older than the rule
        return self.answers[name]

    def value(self, name: str) -> DecisionValue | None:  # noqa: D102 - older than the rule
        return self.answers[name].value if name in self.answers else None


class DecisionProviderError(Exception):
    """The decision provider could not produce a decision."""


@runtime_checkable
class DecisionModel(Protocol):  # noqa: D101 - older than the rule
    provider_name: str
    calibrated: bool

    def decide(  # noqa: D102 - older than the rule
        self, decision_id: str, context: Mapping[str, object], specs: list[DecisionSpec]
    ) -> DecisionResult: ...


def now_ms() -> float:
    """The time of a monotonic clock in milliseconds, to measure how long a call takes."""
    return time.perf_counter() * MILLISECONDS_PER_SECOND
