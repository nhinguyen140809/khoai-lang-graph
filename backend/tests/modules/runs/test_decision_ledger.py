"""The ledger of decisions: the answers of the user to the questions of the agents in every run of
a project, the newest first, with an answer that a later one of the same key replaces marked."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from khoailanggraph.modules.runs.infrastructure.stores.decision_ledger_reader import (
    SqlDecisionLedger,
)
from khoailanggraph.modules.runs.infrastructure.tables import (
    HumanDecisionRow,
    InterruptRow,
    RunRow,
)
from khoailanggraph.modules.workflow import QuestionSource
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.node_id import NodeId

NOW = datetime(2026, 12, 27, tzinfo=UTC).replace(tzinfo=None)
ASK_PLAN = NodeId("ask_plan")
PROJECT = uuid4()
TEACHERS: dict[str, object] = {"choice_keys": [], "text": "Teachers", "number": None}


@pytest.fixture
def session() -> Session:
    engine = sa.create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def _run(session: Session, number: int, project_id: UUID = PROJECT) -> RunId:
    run_id = RunId(uuid4())
    session.add(
        RunRow(
            id=run_id,
            thread_id=uuid4(),
            project_id=project_id,
            number=number,
            started_by=uuid4(),
            workflow_name="requirements_engineering",
            workflow_version=2,
            status="succeeded",
            current_stage="planning",
            run_config_json=b"{}",
            input_json=b"{}",
            created_at=NOW + timedelta(minutes=number),
        )
    )
    session.flush()
    return run_id


def _question(key: str, source: QuestionSource = QuestionSource.AGENT) -> dict[str, object]:
    return {"key": key, "prompt": f"About {key}?", "choices": [], "source": source}


def _decided(  # noqa: PLR0913 - the fields of an interrupt and its decision
    session: Session,
    run_id: RunId,
    minute: int,
    questions: list[dict[str, object]],
    answers: dict[str, object],
    *,
    by_user: bool = True,
) -> None:
    interrupt = InterruptRow(
        id=uuid4(),
        run_id=run_id,
        node=ASK_PLAN,
        prompt="Questions",
        questions_json=json_bytes(questions),
        created_at=NOW,
    )
    session.add(interrupt)
    session.flush()
    session.add(
        HumanDecisionRow(
            id=uuid4(),
            interrupt_id=interrupt.id,
            run_id=run_id,
            decided_by=uuid4() if by_user else None,
            answers_json=json_bytes(answers),
            created_at=NOW + timedelta(minutes=minute),
        )
    )
    session.flush()


def test_a_later_answer_of_the_same_key_replaces_the_earlier_one(session: Session) -> None:
    first, second = _run(session, 1), _run(session, 2)
    _decided(session, first, 1, [_question("audience"), _question("budget")], {})
    _decided(session, second, 2, [_question("audience")], {"audience": TEACHERS})

    entries = SqlDecisionLedger(session).entries_of_project(str(second))

    assert [(entry["question_key"], entry["superseded"]) for entry in entries] == [
        ("audience", False),
        ("audience", True),
        ("budget", False),
    ]
    assert entries[0]["answer"] == TEACHERS
    assert entries[1]["answer"] is None
    assert entries[0]["asked_at"] == ASK_PLAN


def test_only_what_a_person_decided_about_the_questions_of_the_agents_counts(
    session: Session,
) -> None:
    run_id, other_project = _run(session, 1), _run(session, 2, uuid4())
    _decided(session, run_id, 1, [_question("scope", QuestionSource.DEFINITION)], {})
    _decided(session, run_id, 2, [_question("taken_by_itself")], {}, by_user=False)
    _decided(session, other_project, 3, [_question("elsewhere")], {})

    assert SqlDecisionLedger(session).entries_of_project(str(run_id)) == []


def test_an_unknown_run_has_no_ledger(session: Session) -> None:
    assert SqlDecisionLedger(session).entries_of_project(str(uuid4())) == []
