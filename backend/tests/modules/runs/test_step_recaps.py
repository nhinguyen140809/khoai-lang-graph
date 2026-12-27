"""The recap of a step: set when it succeeds, gone when it fails or is taken back, and read by the
later steps of the run and of the next runs of the project."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from khoailanggraph.modules.runs.domain.run_step import RunStep
from khoailanggraph.modules.runs.infrastructure.config import RunInput
from khoailanggraph.modules.runs.infrastructure.stores.run_step_store import SqlRunStepStore
from khoailanggraph.modules.runs.infrastructure.stores.step_recap_reader import SqlStepRecaps
from khoailanggraph.modules.runs.infrastructure.tables import RunRow
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.database.json_bytes import json_bytes
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.stage_name import StageName
from khoailanggraph.shared.kernel.step_recap import (
    AgentNote,
    AgentNoteKind,
    RecapItem,
    StepReason,
    StepRecap,
)

NOW = datetime(2026, 12, 27, tzinfo=UTC).replace(tzinfo=None)
ANALYST = AgentRole("analyst")
ENGINEER = AgentRole("requirement_engineer")


@pytest.fixture
def session() -> Session:
    engine = sa.create_engine("sqlite://")
    Base.metadata.create_all(engine)
    return Session(engine)


def _recap(*created: str, reason: StepReason = StepReason.START) -> StepRecap:
    return StepRecap(
        reason=reason, iteration=0, created=tuple(RecapItem(key, key) for key in created)
    )


def _run(session: Session, project_id: UUID, number: int, retry_from: UUID | None = None) -> RunId:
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
            input_json=json_bytes(RunInput(retry_from_step_id=retry_from).stored()),
            created_at=NOW + timedelta(minutes=number),
        )
    )
    session.flush()
    return run_id


def _step(run_id: RunId, sequence: int, role: AgentRole) -> RunStep:
    return RunStep.begin(
        step_id=uuid4(),
        run_id=run_id,
        sequence=sequence,
        node=NodeId(str(role)),
        agent_role=role,
        stage=StageName("analysis"),
        iteration=0,
        subject_item_id=None,
        now=NOW,
    )


def _kept(session: Session, step: RunStep, recap: StepRecap | None) -> RunStep:
    steps = SqlRunStepStore(session)
    steps.add(step)
    if recap is not None:
        step.succeed(NOW, [], recap)
    else:
        step.fail(NOW, "the model failed", [])
    steps.save(step)
    return step


def test_a_step_that_succeeds_keeps_its_recap_and_reads_it_back(session: Session) -> None:
    step = _kept(session, _step(_run(session, uuid4(), 1), 1, ANALYST), _recap("RA-001"))

    session.commit()
    session.expunge_all()
    read = SqlRunStepStore(session).by_id(step.id)

    assert read is not None
    assert read.recap == _recap("RA-001")


def test_a_step_that_fails_or_is_taken_back_has_no_recap(session: Session) -> None:
    run_id = _run(session, uuid4(), 1)
    failed = _kept(session, _step(run_id, 1, ANALYST), None)
    undone = _kept(session, _step(run_id, 2, ANALYST), _recap("RA-001"))
    undone.undo(NOW, "the process stopped")

    assert (failed.recap, undone.recap) == (None, None)


def test_a_step_reads_the_recaps_of_the_roles_it_may_read_in_its_run(session: Session) -> None:
    run_id = _run(session, uuid4(), 1)
    _kept(session, _step(run_id, 1, ANALYST), _recap("RA-001"))
    _kept(session, _step(run_id, 2, ENGINEER), _recap("REQ-001"))
    _kept(session, _step(run_id, 3, ANALYST), None)

    recaps = SqlStepRecaps(session).recaps_of_run(str(run_id), [ANALYST])

    assert [(record["sequence"], record["recap"]) for record in recaps] == [(1, _recap("RA-001"))]
    assert recaps[0]["in_this_run"]


def test_a_step_reads_its_own_recaps_of_the_latest_earlier_runs_of_its_project(
    session: Session,
) -> None:
    project_id = uuid4()
    oldest, earlier, current = (_run(session, project_id, number) for number in (1, 2, 3))
    other_project = _run(session, uuid4(), 1)
    for run_id, key in ((oldest, "RA-001"), (earlier, "RA-002"), (current, "RA-003")):
        _kept(session, _step(run_id, 1, ANALYST), _recap(key))
    _kept(session, _step(earlier, 2, ENGINEER), _recap("REQ-001"))
    _kept(session, _step(other_project, 1, ANALYST), _recap("RA-009"))

    recaps = SqlStepRecaps(session).recaps_of_earlier_runs(str(current), ANALYST, 1)

    assert [record["recap"] for record in recaps] == [_recap("RA-002")]
    assert not recaps[0]["in_this_run"]
    assert SqlStepRecaps(session).recaps_of_earlier_runs(str(current), ANALYST, 0) == []


def test_a_retry_reads_none_of_the_recaps_of_the_step_it_retries_from_and_after(
    session: Session,
) -> None:
    project_id = uuid4()
    retried = _run(session, project_id, 1)
    kept = _kept(session, _step(retried, 1, ANALYST), _recap("RA-001"))
    taken_back = _kept(session, _step(retried, 2, ANALYST), _recap("RA-002"))
    _kept(session, _step(retried, 3, ANALYST), _recap("RA-003"))
    retry = _run(session, project_id, 2, retry_from=taken_back.id)

    recaps = SqlStepRecaps(session).recaps_of_earlier_runs(str(retry), ANALYST, 1)

    assert [record["sequence"] for record in recaps] == [kept.sequence]


def test_a_recap_is_empty_when_the_step_took_in_nothing_and_wrote_nothing() -> None:
    assert StepRecap(reason=StepReason.START, iteration=0).is_empty
    assert not StepRecap(reason=StepReason.REWORK, iteration=1, directive_ids=("d-1",)).is_empty
    assert not StepRecap(reason=StepReason.START, iteration=0, links_added=1).is_empty


def test_a_recap_reads_back_what_it_wrote_as_json() -> None:
    recap = StepRecap(
        reason=StepReason.MESSAGE,
        iteration=2,
        directive_ids=("d-1",),
        created=(RecapItem("REQ-002", "Booking window"),),
        changed=(RecapItem("REQ-001", "Offline mode"),),
        superseded=(RecapItem("REQ-000", "REQ-000"),),
        links_added=3,
        agent_notes=(AgentNote(AgentNoteKind.CHECK_NEXT, "Check REQ-002."),),
    )

    assert StepRecap.of_json(recap.as_json()) == recap
