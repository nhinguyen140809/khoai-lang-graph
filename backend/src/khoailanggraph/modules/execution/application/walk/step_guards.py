"""The checks before each step of a run: whether it may begin or stops the run. The run asks them
in order; the first that does not let the step proceed decides."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules.execution.domain import messages
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.modules.workflow import NodeId


class Verdict(StrEnum):
    """What a guard decides about the step that is about to begin."""

    PROCEED = "proceed"
    STOP = "stop"
    # A step asked the user: the walk stops until the user answers.
    WAIT = "wait"


class StepGuard(Protocol):
    """One check before a step."""

    def check(self, node: NodeId) -> Verdict:
        """The verdict on the step of `node`."""
        ...


class CancelGuard(StepGuard):
    """A cancelled run takes no further step."""

    def __init__(self, cancelled: Callable[[], bool]) -> None:
        self._cancelled = cancelled

    def check(self, node: NodeId) -> Verdict:  # noqa: ARG002 - the shape of a guard
        """Stop once the run is cancelled."""
        return Verdict.STOP if self._cancelled() else Verdict.PROCEED


class StepLimitGuard(StepGuard):
    """A run takes at most the steps of its limit; the step past it fails the run."""

    def __init__(
        self, steps_taken: Callable[[], int], max_steps: int, fail: Callable[[ErrorCode, str], None]
    ) -> None:
        self._steps_taken = steps_taken
        self._max_steps = max_steps
        self._fail = fail

    def check(self, node: NodeId) -> Verdict:  # noqa: ARG002 - the shape of a guard
        """Stop and fail the run once it has taken all the steps of its limit."""
        if self._steps_taken() < self._max_steps:
            return Verdict.PROCEED
        self._fail(
            ErrorCode.STEP_LIMIT_EXCEEDED,
            messages.STEP_LIMIT_REACHED.format(max_steps=self._max_steps),
        )
        return Verdict.STOP


def verdict_of(guards: list[StepGuard], node: NodeId) -> Verdict:
    """The first verdict that does not let the step proceed, else proceed."""
    for guard in guards:
        verdict = guard.check(node)
        if verdict is not Verdict.PROCEED:
            return verdict
    return Verdict.PROCEED
