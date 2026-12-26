"""What a walk changes of its run and its steps: the moves of the run and of a step while a walker
holds them, and how the runs keep those changes beside what another transaction committed
meanwhile."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from khoailanggraph.modules.runs import (
    ReviewRequest,
    Run,
    RunStep,
    interrupt_store,
    run_directive_sink,
    run_event_log,
    run_store,
)
from khoailanggraph.modules.runs.infrastructure.tables import DirectiveRow, RunRow
from khoailanggraph.modules.workflow import (
    DirectiveKind,
    DirectiveSource,
    NodeId,
    StageName,
    StepStatus,
)
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.types.aggregate_ids import ProjectId, RunId, ThreadId, UserId
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from pathlib import Path

    from sqlalchemy import Engine

NOW = datetime(2026, 12, 1, tzinfo=UTC)
LATER = NOW + timedelta(minutes=5)
FIRST_STAGE = StageName("intent_routing")
NEXT_STAGE = StageName("elicitation")


def _run(status: RunStatus) -> Run:
    return Run(
        id=RunId(uuid4()),
        thread_id=ThreadId(uuid4()),
        project_id=ProjectId(uuid4()),
        number=1,
        started_by=UserId(uuid4()),
        workflow_name="requirements_engineering",
        workflow_version=1,
        status=status,
        current_stage=FIRST_STAGE,
        iteration_count=0,
        config=MappingProxyType({}),
        retry_of_run_id=None,
        failure=None,
        usage=MappingProxyType({}),
        step_count=0,
        last_event_id=0,
        run_input=MappingProxyType({}),
        started_at=None,
        finished_at=None,
        created_at=NOW,
        updated_at=NOW,
    )


def test_a_walker_starts_a_queued_run_and_keeps_the_time_it_first_started() -> None:
    run = _run(RunStatus.QUEUED)

    run.begin_walk(NOW)
    run.begin_walk(LATER)

    assert (run.status, run.started_at) == (RunStatus.RUNNING, NOW)


def test_a_step_counts_in_the_run_and_moves_it_to_its_stage() -> None:
    run = _run(RunStatus.RUNNING)

    numbers = [run.begin_step(FIRST_STAGE), run.begin_step(NEXT_STAGE)]

    assert (numbers, run.step_count, run.current_stage) == ([1, 2], 2, NEXT_STAGE)


def test_a_failed_run_keeps_the_stage_where_it_failed() -> None:
    run = _run(RunStatus.RUNNING)
    run.reach(NEXT_STAGE, 2)

    run.fail(NOW, ErrorCode.NODE_FAILED, "the step failed")

    assert run.failure is not None
    assert (run.status, run.failure.stage, run.finished_at) == (RunStatus.FAILED, NEXT_STAGE, NOW)


def test_a_finished_run_counts_no_more_steps() -> None:
    run = _run(RunStatus.RUNNING)
    run.succeed(NOW)

    with pytest.raises(AppError) as raised:
        run.begin_step(NEXT_STAGE)

    assert raised.value.code == ErrorCode.INVALID_STATE


def test_a_cancelled_run_still_counts_what_a_call_that_ended_later_used() -> None:
    run = _run(RunStatus.CANCELLED)

    run.record_usage({"cost_usd": 0.25})

    assert run.usage == {"cost_usd": 0.25}


def test_only_a_running_run_waits_for_a_review() -> None:
    run = _run(RunStatus.QUEUED)

    with pytest.raises(AppError) as raised:
        run.pause()

    assert raised.value.code == ErrorCode.INVALID_STATE


@pytest.fixture
def engine(tmp_path: Path) -> Engine:
    engine = sa.create_engine(f"sqlite:///{tmp_path / 'runs.db'}")
    Base.metadata.create_all(engine)
    return engine


def _stored(engine: Engine, status: RunStatus) -> RunId:
    run_id = RunId(uuid4())
    with Session(engine) as session:
        session.add(
            RunRow(
                id=run_id,
                thread_id=uuid4(),
                project_id=uuid4(),
                number=1,
                started_by=uuid4(),
                workflow_name="requirements_engineering",
                workflow_version=1,
                status=status,
                current_stage=FIRST_STAGE,
                run_config_json=b"{}",
                usage_json=b"{}",
                created_at=NOW,
            )
        )
        session.commit()
    return run_id


def test_a_walk_keeps_its_changes_without_undoing_a_cancel_committed_meanwhile(
    engine: Engine,
) -> None:
    run_id = _stored(engine, RunStatus.RUNNING)
    with Session(engine) as walk_session:
        states = run_store(walk_session)
        run = states.current(run_id)
        assert run is not None
        with Session(engine) as request_session:
            request_session.get_one(RunRow, run_id).status = RunStatus.CANCELLED
            request_session.commit()
        run.begin_step(NEXT_STAGE)

        states.save(run)
        walk_session.commit()

    with Session(engine) as session:
        row = session.get_one(RunRow, run_id)
        assert (row.status, row.step_count, row.current_stage) == (
            RunStatus.CANCELLED,
            1,
            NEXT_STAGE,
        )


def _step() -> RunStep:
    return RunStep.begin(
        step_id=uuid4(),
        run_id=RunId(uuid4()),
        sequence=1,
        node=NodeId("planner"),
        agent_role=None,
        stage=FIRST_STAGE,
        iteration=0,
        subject_item_id=None,
        now=NOW,
    )


def test_a_step_ends_once_with_what_it_produced() -> None:
    step = _step()
    step.record_calls("model-a", {"cost_usd": 0.5}, 2)

    step.succeed(LATER, [{"item_id": "a"}])

    assert (step.status, step.finished_at, step.llm_calls, [dict(e) for e in step.produced]) == (
        StepStatus.SUCCEEDED,
        LATER,
        2,
        [{"item_id": "a"}],
    )
    with pytest.raises(AppError) as raised:
        step.fail(LATER, "late", [])
    assert raised.value.code == ErrorCode.INVALID_STATE


def test_a_lost_step_is_taken_back_even_when_it_had_ended() -> None:
    step = _step()
    step.succeed(NOW, [])

    step.undo(LATER, "the process stopped")

    assert (step.status, step.error, step.finished_at) == (
        StepStatus.FAILED,
        "the process stopped",
        LATER,
    )


def test_the_log_of_a_run_numbers_its_events_from_one(engine: Engine) -> None:
    run_id = _stored(engine, RunStatus.RUNNING)
    with Session(engine) as session:
        events = run_event_log(session)
        before = events.last_sequence(run_id)

        sequences = [
            events.append(run_id, RunEventType.NODE_START, {}),
            events.append(run_id, RunEventType.NODE_END, {}),
        ]

        assert (before, sequences, events.last_sequence(run_id)) == (0, [1, 2], 2)


def _review(run_id: RunId) -> ReviewRequest:
    return ReviewRequest(
        run_id=run_id,
        step_id=uuid4(),
        node="checkpoint_personas",
        prompt="Review the personas.",
        options=[{"key": "approve"}],
        questions=[],
        review_artifacts=[],
    )


def test_a_review_waits_until_a_user_answers_it(engine: Engine) -> None:
    run_id = _stored(engine, RunStatus.RUNNING)
    with Session(engine) as session:
        interrupts = interrupt_store(session)

        interrupt_id = interrupts.ask(_review(run_id))

        asked = interrupts.by_id(interrupt_id)
        assert asked is not None
        assert (
            interrupts.has_pending(run_id),
            asked.prompt,
            interrupts.user_decision_of(asked.id),
        ) == (
            True,
            "Review the personas.",
            None,
        )


def test_an_answer_given_at_once_counts_as_no_answer_of_a_user(engine: Engine) -> None:
    run_id = _stored(engine, RunStatus.RUNNING)
    with Session(engine) as session:
        interrupts = interrupt_store(session)

        interrupts.answer_at_once(_review(run_id), "approve", NOW)
        session.flush()

        assert (interrupts.has_pending(run_id), interrupts.last_answered_by_user(run_id)) == (
            False,
            None,
        )


def test_a_directive_keeps_the_step_that_received_it_first(engine: Engine) -> None:
    run_id = _stored(engine, RunStatus.RUNNING)
    first_step, later_step = uuid4(), uuid4()
    with Session(engine) as session:
        directives = run_directive_sink(session)
        directive_id = directives.create_directive(
            str(run_id),
            DirectiveKind.REWORK,
            target_node=NodeId("planner"),
            source=DirectiveSource.REVIEW_FEEDBACK,
            iteration=0,
            instruction="Add a persona.",
            items=[],
        )

        directives.mark_received([directive_id], first_step)
        directives.mark_received([directive_id], later_step)
        session.flush()

        directive = directives.read_directive(directive_id)
        stored = session.get_one(DirectiveRow, UUID(directive_id))
        assert directive is not None
        assert (directive["consumed"], stored.consumed_by_step_id) == (True, first_step)
