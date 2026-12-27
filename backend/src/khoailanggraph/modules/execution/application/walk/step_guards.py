"""The checks before each step of a run: whether it may begin, stop the run, or wait for the intent
router to read the messages that came meanwhile. The run asks them in order; the first that does
not let the step proceed decides."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING, Protocol

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.domain import messages
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable, Sized

    from khoailanggraph.modules.workflow import NodeId

INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER


class Verdict(StrEnum):
    """What a guard decides about the step that is about to begin."""

    PROCEED = "proceed"
    STOP = "stop"
    # The messages that wait go to the intent router before the step.
    REDIRECT = "redirect"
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


class MessageGuard(StepGuard):
    """A message that the user sent meanwhile is read by the intent router before the next step."""

    def __init__(self, pending_messages: Callable[[], Sized]) -> None:
        self._pending_messages = pending_messages

    def check(self, node: NodeId) -> Verdict:
        """Redirect to the intent router while messages wait, unless it is the next step."""
        if node != INTENT_ROUTER and len(self._pending_messages()):
            return Verdict.REDIRECT
        return Verdict.PROCEED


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
