"""The interrupts of the runs in the database for a walk: the rows of `interrupts` and
`human_decisions`, read and written with the synchronous session of the walk."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.runs.application.run_state.interrupt_store import InterruptStore
from khoailanggraph.modules.runs.domain.interrupt import InterruptStatus, ReviewDecision
from khoailanggraph.modules.runs.infrastructure.repositories.repositories import interrupt_of_row
from khoailanggraph.modules.runs.infrastructure.tables import HumanDecisionRow, InterruptRow
from khoailanggraph.shared.database.json_bytes import json_bytes_with_text, read_object
from khoailanggraph.shared.ids.random_ids import new_id

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from sqlalchemy.orm import Session

    from khoailanggraph.modules.runs.application.run_state.interrupt_store import ReviewRequest
    from khoailanggraph.modules.runs.domain.interrupt import Interrupt
    from khoailanggraph.shared.kernel.aggregate_ids import RunId


class SqlInterruptStore(InterruptStore):
    """The interrupts and the answers to them, read and written through the session of a walk."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def ask(self, review: ReviewRequest) -> UUID:
        """See the port."""
        row = _interrupt_row(review)
        self._session.add(row)
        self._session.flush()
        return row.id

    def answer_at_once(self, review: ReviewRequest, option: str, now: datetime) -> None:
        """See the port."""
        row = _interrupt_row(review)
        row.status = InterruptStatus.RESOLVED
        row.resolved_at = now
        self._session.add(row)
        self._session.flush()
        self._session.add(
            HumanDecisionRow(
                id=new_id(),
                interrupt_id=row.id,
                run_id=review.run_id,
                decided_by=None,
                option=option,
                feedback=None,
                answers_json=json_bytes_with_text({}),
            )
        )

    def asked_in_step(self, step_id: UUID) -> list[Interrupt]:
        """See the port."""
        rows = self._session.scalars(
            select(InterruptRow)
            .where(InterruptRow.step_id == step_id)
            .order_by(InterruptRow.created_at, InterruptRow.id)
        )
        return [interrupt_of_row(row) for row in rows]

    def by_id(self, interrupt_id: UUID) -> Interrupt | None:
        """See the port."""
        row = self._session.get(InterruptRow, interrupt_id)
        return None if row is None else interrupt_of_row(row)

    def user_decision_of(self, interrupt_id: UUID) -> ReviewDecision | None:
        """See the port."""
        row = self._session.scalar(
            select(HumanDecisionRow).where(
                HumanDecisionRow.interrupt_id == interrupt_id,
                HumanDecisionRow.decided_by.is_not(None),
            )
        )
        if row is None or row.decided_by is None:
            return None
        return ReviewDecision(
            id=row.id,
            interrupt_id=row.interrupt_id,
            run_id=row.run_id,
            decided_by=row.decided_by,
            option=row.option,
            feedback=row.feedback,
            answers=MappingProxyType(
                {
                    key: MappingProxyType(answer)
                    for key, answer in read_object(row.answers_json).items()
                    if isinstance(answer, dict)
                }
            ),
            created_at=row.created_at,
        )

    def has_pending(self, run_id: RunId) -> bool:
        """See the port."""
        pending = self._session.scalar(
            select(InterruptRow.id)
            .where(InterruptRow.run_id == run_id, InterruptRow.status == InterruptStatus.PENDING)
            .limit(1)
        )
        return pending is not None

    def last_answered_by_user(self, run_id: RunId) -> UUID | None:
        """See the port."""
        return self._session.scalar(
            select(HumanDecisionRow.interrupt_id)
            .where(HumanDecisionRow.run_id == run_id, HumanDecisionRow.decided_by.is_not(None))
            .order_by(HumanDecisionRow.created_at.desc())
            .limit(1)
        )


def _interrupt_row(review: ReviewRequest) -> InterruptRow:
    return InterruptRow(
        id=new_id(),
        run_id=review.run_id,
        step_id=review.step_id,
        node=review.node,
        prompt=review.prompt,
        options_json=json_bytes_with_text([dict(option) for option in review.options]),
        questions_json=json_bytes_with_text([dict(question) for question in review.questions]),
        artifacts_json=json_bytes_with_text([dict(ref) for ref in review.review_artifacts]),
    )


def interrupt_store(session: Session) -> InterruptStore:
    """The interrupts of the runs, read and written through the synchronous session of a walk."""
    return SqlInterruptStore(session)
