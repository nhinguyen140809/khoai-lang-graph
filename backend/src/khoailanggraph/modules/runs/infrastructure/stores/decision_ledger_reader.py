"""The answers of the user to the questions of the agents in the database, as the steps of a walk
read them, with its synchronous session."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.runs.infrastructure.tables import (
    HumanDecisionRow,
    InterruptRow,
    RunRow,
)
from khoailanggraph.modules.workflow import DecisionLedger, DecisionLedgerEntry, QuestionSource
from khoailanggraph.shared.database.json_bytes import read_object, read_objects
from khoailanggraph.shared.ids.random_ids import UUID
from khoailanggraph.shared.kernel.aggregate_ids import RunId

if TYPE_CHECKING:
    from sqlalchemy.orm import Session


class SqlDecisionLedger(DecisionLedger):
    """The decisions that a person made at the reviews of a project, read through the session of
    a walk; a decision that the walk took by itself, when the review was off, is not one."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def entries_of_project(self, run_id: str) -> list[DecisionLedgerEntry]:
        """See the port."""
        run = self._session.get(RunRow, RunId(UUID(run_id)))
        if run is None:
            return []
        rows = self._session.execute(
            select(InterruptRow, HumanDecisionRow)
            .join(HumanDecisionRow, HumanDecisionRow.interrupt_id == InterruptRow.id)
            .join(RunRow, RunRow.id == InterruptRow.run_id)
            .where(RunRow.project_id == run.project_id, HumanDecisionRow.decided_by.is_not(None))
            .order_by(HumanDecisionRow.created_at.desc(), HumanDecisionRow.id)
        ).all()
        entries: list[DecisionLedgerEntry] = []
        answered: set[str] = set()
        for interrupt, decision in rows:
            answers = read_object(decision.answers_json)
            for question in read_objects(interrupt.questions_json):
                key = question.get("key")
                if question.get("source") != QuestionSource.AGENT or not isinstance(key, str):
                    continue
                answer = answers.get(key)
                entries.append(
                    DecisionLedgerEntry(
                        question_key=key,
                        question=question,
                        answer=answer if isinstance(answer, dict) else None,
                        asked_at=interrupt.node,
                        run_id=str(interrupt.run_id),
                        decided_at=decision.created_at,
                        superseded=key in answered,
                    )
                )
                answered.add(key)
        return entries


def run_decision_ledger(session: Session) -> DecisionLedger:
    """The answers of the user to the questions of the agents, read through the synchronous
    session of a walk."""
    return SqlDecisionLedger(session)
