"""A question of a run to the user, at a review of the workflow, and the answer that resolves it."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.shared.types.errors import invalid_state

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.types.user_id import UserId


class InterruptStatus(StrEnum):
    """Whether a question of a run to the user waits, got its answer or was dropped."""

    PENDING = "pending"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"


@dataclass(slots=True, kw_only=True)
class Interrupt:
    """A question of a run to the user at a node of the workflow: the prompt, the options and the
    questions of the definition version that the run froze, and the artifacts under review.

    Its lifecycle: a pending interrupt is resolved by an answer or cancelled with its run; then it
    never changes again. `options` and `questions` are the JSON entries that the interrupt keeps,
    read only."""

    id: UUID
    run_id: RunId
    step_id: UUID | None
    node: str
    prompt: str
    options: Sequence[Mapping[str, object]]
    questions: Sequence[Mapping[str, object]]
    reviewed_artifact_ids: frozenset[UUID]
    status: InterruptStatus
    created_at: datetime
    resolved_at: datetime | None

    def resolve(self, now: datetime) -> None:
        """Mark the interrupt answered; an interrupt that does not wait raises `invalid_state`."""
        self._check_pending()
        self.status = InterruptStatus.RESOLVED
        self.resolved_at = now

    def cancel(self) -> None:
        """Drop the interrupt that waits, with its run."""
        self._check_pending()
        self.status = InterruptStatus.CANCELLED

    def _check_pending(self) -> None:
        if self.status is not InterruptStatus.PENDING:
            raise invalid_state(messages.RUN_NOT_AT_INTERRUPT)


@dataclass(frozen=True, slots=True, kw_only=True)
class ReviewDecision:
    """The answer of the user to an interrupt: the option, the feedback and the answers to its
    questions by their key."""

    id: UUID
    interrupt_id: UUID
    run_id: RunId
    decided_by: UserId
    option: str | None
    feedback: str | None
    answers: Mapping[str, Mapping[str, object]]
    created_at: datetime
