"""What a walk of a run needs of the interrupts of the runs: to ask a review at a checkpoint, to
keep the answer that a checkpoint gave at once, and to read the review that the walk goes on from.
A walk works in the one synchronous transaction it holds, so every method reads and writes in it."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.modules.runs.domain.interrupt import Interrupt, ReviewDecision
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


@dataclass(frozen=True, slots=True, kw_only=True)
class ReviewRequest:
    """The review that a step of a run asks at a checkpoint: what it asks, the options and the
    questions it offers, and the artifacts it shows, as the JSON entries of the workflow."""

    run_id: RunId
    step_id: UUID
    node: str
    prompt: str
    options: Sequence[Mapping[str, object]]
    questions: Sequence[Mapping[str, object]]
    review_artifacts: Sequence[Mapping[str, object]]


class InterruptStore(Protocol):
    """The interrupts of the runs and the answers to them, read and written in the transaction of
    a walk.

    Part of the run state store; the package docstring lists its ports.
    """

    def ask(self, review: ReviewRequest) -> UUID:
        """Keep a pending interrupt that asks the review, and return its id."""
        ...

    def answer_at_once(self, review: ReviewRequest, option: str, now: datetime) -> None:
        """Keep the review as an interrupt resolved at `now` with `option`, which the checkpoint
        chose without asking anyone."""
        ...

    def asked_in_step(self, step_id: UUID) -> list[Interrupt]:
        """The interrupts that a step asked, the first first."""
        ...

    def by_id(self, interrupt_id: UUID) -> Interrupt | None:
        """The interrupt with this id; None when there is none."""
        ...

    def user_decision_of(self, interrupt_id: UUID) -> ReviewDecision | None:
        """The answer of a user to the interrupt; None while no user has answered it."""
        ...

    def has_pending(self, run_id: RunId) -> bool:
        """Whether an interrupt of the run waits for an answer."""
        ...

    def last_answered_by_user(self, run_id: RunId) -> UUID | None:
        """The interrupt of the run that a user answered last; None when a user answered none."""
        ...
