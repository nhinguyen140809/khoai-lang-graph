"""The life of a run and of an interrupt, and the operations of the runs over fakes of their
repositories and ports: who may open a run, what stopping, retrying and answering a run checks,
and what each of them changes."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

import pytest

from khoailanggraph.modules.runs.application.ports import (
    KeptRunCalls,
    MonthlyBudget,
    RetrySettings,
    RetrySettingsResolution,
    RunEventsBesideWalk,
    ThreadOfRun,
    WaitingMessage,
)
from khoailanggraph.modules.runs.application.run_access import RunAccess
from khoailanggraph.modules.runs.application.run_cancellation import RunCancellation
from khoailanggraph.modules.runs.application.run_resumption import (
    InterruptAnswer,
    RunResumption,
)
from khoailanggraph.modules.runs.application.run_retry import RetryField, RunRetry
from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.runs.domain.interrupt import (
    Interrupt,
    InterruptStatus,
    ReviewDecision,
)
from khoailanggraph.modules.runs.domain.repositories import (
    InterruptRepository,
    RunRepository,
    WaitingStepRepository,
)
from khoailanggraph.modules.runs.domain.run import (
    FINISHED_RUN_STATUSES,
    RUN_TRANSITIONS,
    UNFINISHED_RUN_STATUSES,
    NewRun,
    Run,
)
from khoailanggraph.modules.runs.domain.run_choices import RunChoices
from khoailanggraph.modules.runs.domain.run_step import RunStep
from khoailanggraph.modules.workflow import StageName
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ProjectId, RunId, ThreadId
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.kernel.step_status import StepStatus
from khoailanggraph.shared.types.errors import AppError, ErrorCode
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.user_id import UserId

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence

NOW = datetime(2026, 12, 1, tzinfo=UTC)
STAGE = StageName("elicitation")
OPTION_APPROVE = "approve"
OPTION_REVISE = "revise"


def _run(*, status: RunStatus = RunStatus.RUNNING, project_id: ProjectId | None = None) -> Run:
    return Run(
        id=RunId(uuid4()),
        thread_id=ThreadId(uuid4()),
        project_id=project_id or ProjectId(uuid4()),
        number=1,
        started_by=UserId(uuid4()),
        workflow_name="requirements_engineering",
        workflow_version=2,
        status=status,
        current_stage=STAGE,
        iteration_count=0,
        config=MappingProxyType({}),
        retry_of_run_id=None,
        failure=None,
        step_count=0,
        last_event_id=0,
        run_input=MappingProxyType({}),
        started_at=NOW,
        finished_at=None,
        created_at=NOW,
        updated_at=NOW,
    )


def _interrupt(
    run_id: RunId,
    *,
    status: InterruptStatus = InterruptStatus.PENDING,
    artifact_id: ArtifactId | None = None,
) -> Interrupt:
    return Interrupt(
        id=uuid4(),
        run_id=run_id,
        step_id=None,
        node="review",
        prompt="Review the draft.",
        options=(
            {"key": OPTION_APPROVE},
            {"key": OPTION_REVISE, "requires_feedback": True},
        ),
        questions=(),
        reviewed_artifact_ids=frozenset() if artifact_id is None else frozenset({artifact_id}),
        status=status,
        created_at=NOW,
        resolved_at=None,
    )


class InMemoryRunRepository(RunRepository):
    def __init__(self, *runs: Run, step_stages: Mapping[UUID, StageName] | None = None) -> None:
        self.runs = {run.id: run for run in runs}
        self.step_stages = dict(step_stages or {})
        self.step_runs: dict[UUID, UUID] = {}
        self.locked_ids: list[UUID] = []
        self.refuse_start = False
        self.started: dict[RunId, NewRun] = {}

    async def by_id(self, run_id: RunId) -> Run | None:
        return self.runs.get(run_id)

    async def locked(self, run_id: RunId) -> Run | None:
        self.locked_ids.append(run_id)
        return self.runs.get(run_id)

    async def has_unfinished_run_in_project(self, project_id: ProjectId) -> bool:
        return any(
            run.project_id == project_id and not run.is_finished for run in self.runs.values()
        )

    async def stage_of_step(self, run_id: RunId, step_id: UUID) -> StageName | None:
        return self.step_stages.get(step_id) if self.step_runs.get(step_id) == run_id else None

    async def start(self, new_run: NewRun) -> Run | None:
        if self.refuse_start:
            return None
        run = replace(
            _run(status=RunStatus.QUEUED, project_id=new_run.project_id),
            id=new_run.id,
            thread_id=new_run.thread_id,
            started_by=new_run.started_by,
            workflow_version=new_run.workflow_version,
            current_stage=new_run.current_stage,
            config=new_run.config,
            retry_of_run_id=new_run.retry_of_run_id,
            run_input=MappingProxyType({"retry_from_step_id": str(new_run.retry_from_step_id)}),
        )
        self.runs[run.id] = run
        self.started[run.id] = new_run
        return run

    async def save(self, run: Run) -> None:
        self.runs[run.id] = run


class InMemoryInterruptRepository(InterruptRepository):
    def __init__(self, *interrupts: Interrupt) -> None:
        self.interrupts = {interrupt.id: interrupt for interrupt in interrupts}
        self.decisions: list[ReviewDecision] = []

    async def by_id(self, interrupt_id: UUID) -> Interrupt | None:
        return self.interrupts.get(interrupt_id)

    async def pending_of_run(self, run_id: RunId) -> Sequence[Interrupt]:
        return [
            interrupt
            for interrupt in self.interrupts.values()
            if interrupt.run_id == run_id and interrupt.status is InterruptStatus.PENDING
        ]

    async def save(self, interrupt: Interrupt) -> None:
        self.interrupts[interrupt.id] = interrupt

    async def add_decision(self, decision: ReviewDecision) -> None:
        self.decisions.append(decision)


class InMemoryWaitingStepRepository(WaitingStepRepository):
    def __init__(self, *steps: RunStep) -> None:
        self.steps = {step.id: step for step in steps}

    async def waiting_of_run(self, run_id: RunId) -> Sequence[RunStep]:
        return [step for step in self.steps.values() if step.run_id == run_id and step.is_waiting]

    async def save(self, step: RunStep) -> None:
        self.steps[step.id] = step


class FakeThreadOfRun(ThreadOfRun):
    def __init__(self, *waiting: WaitingMessage) -> None:
        self.stages: dict[UUID, StageName] = {}
        self.waiting = list(waiting)
        self.undelivered: list[UUID] = []

    async def record_stage(self, thread_id: ThreadId, stage: StageName) -> None:
        self.stages[thread_id] = stage

    async def waiting_messages(self, thread_id: ThreadId) -> list[WaitingMessage]:
        return list(self.waiting)

    async def undeliver_messages(self, message_ids: Collection[UUID]) -> None:
        self.undelivered.extend(message_ids)


class FakeRunEventsBesideWalk(RunEventsBesideWalk):
    """The events written beside a walk, numbered from 1."""

    def __init__(self) -> None:
        self.appended: list[tuple[RunId, RunEventType]] = []

    async def commit_and_append(
        self, run_id: RunId, event: RunEventType, data: Mapping[str, object]
    ) -> int:
        self.appended.append((run_id, event))
        return len(self.appended)


class FakeKeptRunCalls(KeptRunCalls):
    """Keeps nothing and counts the runs whose calls were forgotten."""

    def __init__(self) -> None:
        self.forgotten: list[RunId] = []

    async def forget(self, run_id: RunId) -> None:
        self.forgotten.append(run_id)


class FakeMonthlyBudget(MonthlyBudget):
    def __init__(self, *, exceeded: bool = False) -> None:
        self.exceeded = exceeded

    async def ensure_left(self, user_id: UUID) -> None:
        if self.exceeded:
            raise AppError(ErrorCode.BUDGET_EXCEEDED, "The budget of this month is spent.")


class FakeRetrySettingsResolution(RetrySettingsResolution):
    async def resolve(self, run: Run, user_id: UUID) -> RetrySettings:
        return RetrySettings(
            config=MappingProxyType({"max_steps": 5}),
            choices=RunChoices(models={AgentRole("writer"): ModelId("m")}),
        )


async def _open_to(opened: set[UUID], project_id: ProjectId, user_id: UUID) -> bool:
    return project_id in opened


def _resumption(
    runs: InMemoryRunRepository,
    interrupts: InMemoryInterruptRepository,
    budget: MonthlyBudget | None = None,
) -> RunResumption:
    return RunResumption(
        runs,
        interrupts,
        budget=budget or FakeMonthlyBudget(),
        clock=lambda: NOW,
        new_id=uuid4,
    )


def _retry(runs: InMemoryRunRepository, budget: MonthlyBudget | None = None) -> RunRetry:
    return RunRetry(
        runs,
        budget=budget or FakeMonthlyBudget(),
        settings=FakeRetrySettingsResolution(),
        new_id=uuid4,
    )


# The life of a run.


def test_every_status_has_its_moves_and_a_finished_run_moves_to_none() -> None:
    assert set(RUN_TRANSITIONS) == set(RunStatus)
    assert set(RunStatus) == UNFINISHED_RUN_STATUSES | FINISHED_RUN_STATUSES
    assert all(not RUN_TRANSITIONS[status] for status in FINISHED_RUN_STATUSES)


@pytest.mark.parametrize("status", sorted(UNFINISHED_RUN_STATUSES))
def test_an_unfinished_run_can_be_cancelled(status: RunStatus) -> None:
    run = _run(status=status)

    run.cancel(NOW)

    assert (run.status, run.finished_at, run.is_finished) == (RunStatus.CANCELLED, NOW, True)


@pytest.mark.parametrize("status", sorted(FINISHED_RUN_STATUSES))
def test_a_finished_run_refuses_a_cancel(status: RunStatus) -> None:
    run = _run(status=status)

    with pytest.raises(AppError) as raised:
        run.cancel(NOW)

    assert raised.value.code is ErrorCode.INVALID_STATE
    assert run.status is status


@pytest.mark.parametrize("status", sorted(set(RunStatus) - {RunStatus.INTERRUPTED}))
def test_only_a_run_that_waits_for_a_review_resumes(status: RunStatus) -> None:
    run = _run(status=status)

    with pytest.raises(AppError) as raised:
        run.resume()

    assert raised.value.code is ErrorCode.INVALID_STATE


def test_a_run_that_waits_for_a_review_resumes_running() -> None:
    run = _run(status=RunStatus.INTERRUPTED)

    run.resume()

    assert run.status is RunStatus.RUNNING


# The life of an interrupt.


def test_a_pending_interrupt_is_resolved_once() -> None:
    interrupt = _interrupt(RunId(uuid4()))

    interrupt.resolve(NOW)

    assert (interrupt.status, interrupt.resolved_at) == (InterruptStatus.RESOLVED, NOW)
    with pytest.raises(AppError):
        interrupt.resolve(NOW)
    with pytest.raises(AppError):
        interrupt.cancel()


# Who may open a run.


async def test_a_run_of_a_project_the_user_may_not_open_reads_like_a_missing_one() -> None:
    run = _run()
    access = RunAccess(
        InMemoryRunRepository(run),
        can_open_project=lambda project_id, user_id: _open_to(set(), project_id, user_id),
    )

    for run_id in (run.id, RunId(uuid4())):
        with pytest.raises(AppError) as raised:
            await access.open_run(run_id, UserId(UserId(uuid4())))
        assert (raised.value.code, raised.value.detail) == (
            ErrorCode.NOT_FOUND,
            messages.RUN_NOT_FOUND,
        )


async def test_a_run_of_a_project_the_user_may_open_is_found() -> None:
    run = _run()
    access = RunAccess(
        InMemoryRunRepository(run),
        can_open_project=lambda project_id, user_id: _open_to(
            {run.project_id}, project_id, user_id
        ),
    )

    assert await access.open_run(run.id, UserId(uuid4())) is run


# Stopping a run.


async def test_a_cancel_stops_the_run_and_what_waits_in_it_under_the_lock() -> None:
    run, reply = _run(status=RunStatus.INTERRUPTED), _run(status=RunStatus.RUNNING)
    interrupt = _interrupt(run.id)
    asked = RunStep.begin(
        step_id=uuid4(),
        run_id=run.id,
        sequence=1,
        node=NodeId("checkpoint_plan"),
        agent_role=None,
        stage=STAGE,
        iteration=0,
        subject_item_id=None,
        now=NOW,
    )
    asked.wait()
    runs = InMemoryRunRepository(run, reply)
    for_run, for_no_run, for_reply = (
        WaitingMessage(id=uuid4(), run_id=run.id),
        WaitingMessage(id=uuid4(), run_id=None),
        WaitingMessage(id=uuid4(), run_id=reply.id),
    )
    thread = FakeThreadOfRun(for_run, for_no_run, for_reply)
    events, kept_calls = FakeRunEventsBesideWalk(), FakeKeptRunCalls()
    cancellation = RunCancellation(
        runs,
        InMemoryInterruptRepository(interrupt),
        InMemoryWaitingStepRepository(asked),
        thread=thread,
        events=events,
        kept_calls=kept_calls,
        clock=lambda: NOW,
    )

    cancelled = await cancellation.cancel(run.id)

    assert runs.locked_ids == [run.id]
    assert (cancelled.status, cancelled.finished_at) == (RunStatus.CANCELLED, NOW)
    assert interrupt.status is InterruptStatus.CANCELLED
    assert (asked.status, asked.finished_at) == (StepStatus.FAILED, NOW)
    assert thread.stages == {run.thread_id: STAGE}
    assert thread.undelivered == [for_run.id, for_no_run.id], "the reply keeps what waits for it"
    assert (events.appended, cancelled.last_event_id) == ([(run.id, RunEventType.DONE)], 1)
    assert kept_calls.forgotten == [run.id], "no step of a cancelled run runs again"


async def test_a_cancel_of_a_finished_run_changes_nothing() -> None:
    run = _run(status=RunStatus.SUCCEEDED)
    thread, kept_calls = FakeThreadOfRun(), FakeKeptRunCalls()
    cancellation = RunCancellation(
        InMemoryRunRepository(run),
        InMemoryInterruptRepository(),
        InMemoryWaitingStepRepository(),
        thread=thread,
        events=FakeRunEventsBesideWalk(),
        kept_calls=kept_calls,
        clock=lambda: NOW,
    )

    with pytest.raises(AppError) as raised:
        await cancellation.cancel(run.id)

    assert raised.value.code is ErrorCode.INVALID_STATE
    assert (thread.stages, thread.undelivered, kept_calls.forgotten) == ({}, [], [])


async def test_a_cancel_of_a_run_gone_since_reads_like_a_missing_one() -> None:
    cancellation = RunCancellation(
        InMemoryRunRepository(),
        InMemoryInterruptRepository(),
        InMemoryWaitingStepRepository(),
        thread=FakeThreadOfRun(),
        events=FakeRunEventsBesideWalk(),
        kept_calls=FakeKeptRunCalls(),
        clock=lambda: NOW,
    )

    with pytest.raises(AppError) as raised:
        await cancellation.cancel(RunId(uuid4()))

    assert raised.value.code is ErrorCode.NOT_FOUND


# Starting a run again from a step.


def _finished_run_with_step() -> tuple[Run, UUID, InMemoryRunRepository]:
    run = _run(status=RunStatus.FAILED)
    step_id = uuid4()
    runs = InMemoryRunRepository(run, step_stages={step_id: StageName("validation")})
    runs.step_runs[step_id] = run.id
    return run, step_id, runs


async def test_a_retry_queues_a_run_from_the_stage_of_the_step() -> None:
    run, step_id, runs = _finished_run_with_step()
    user_id = UserId(uuid4())

    retry = await _retry(runs).retry(run, user_id, step_id)

    assert (retry.status, retry.current_stage, retry.retry_of_run_id) == (
        RunStatus.QUEUED,
        StageName("validation"),
        run.id,
    )
    assert (retry.thread_id, retry.started_by, retry.workflow_version) == (
        run.thread_id,
        user_id,
        run.workflow_version,
    )
    assert dict(retry.config) == {"max_steps": 5}
    assert dict(retry.run_input) == {"retry_from_step_id": str(step_id)}
    assert runs.started[retry.id].choices == RunChoices(models={AgentRole("writer"): ModelId("m")})


async def test_a_retry_is_refused_while_the_project_has_an_unfinished_run() -> None:
    run, step_id, runs = _finished_run_with_step()
    other = replace(_run(), project_id=run.project_id)
    runs.runs[other.id] = other

    with pytest.raises(AppError) as raised:
        await _retry(runs).retry(run, UserId(uuid4()), step_id)

    assert raised.value.code is ErrorCode.RUN_ALREADY_ACTIVE


async def test_a_retry_from_a_step_of_another_run_is_a_problem_of_the_step() -> None:
    run, _, runs = _finished_run_with_step()

    with pytest.raises(AppError) as raised:
        await _retry(runs).retry(run, UserId(uuid4()), uuid4())

    assert raised.value.code is ErrorCode.VALIDATION_FAILED
    assert [problem["field"] for problem in raised.value.errors] == [RetryField.FROM_STEP]


async def test_a_retry_without_budget_left_starts_nothing() -> None:
    run, step_id, runs = _finished_run_with_step()

    with pytest.raises(AppError) as raised:
        await _retry(runs, FakeMonthlyBudget(exceeded=True)).retry(run, UserId(uuid4()), step_id)

    assert raised.value.code is ErrorCode.BUDGET_EXCEEDED
    assert list(runs.runs) == [run.id]


async def test_a_retry_that_another_request_raced_is_refused() -> None:
    run, step_id, runs = _finished_run_with_step()
    runs.refuse_start = True

    with pytest.raises(AppError) as raised:
        await _retry(runs).retry(run, UserId(uuid4()), step_id)

    assert raised.value.code is ErrorCode.RUN_ALREADY_ACTIVE


# Answering the interrupt of a run.


async def test_an_answer_resolves_the_interrupt_keeps_the_decision_and_resumes_the_run() -> None:
    run = _run(status=RunStatus.INTERRUPTED)
    interrupt = _interrupt(run.id)
    runs, interrupts = InMemoryRunRepository(run), InMemoryInterruptRepository(interrupt)
    user_id = UserId(uuid4())

    resolved = await _resumption(runs, interrupts).resume(
        run.id, user_id, InterruptAnswer(interrupt_id=str(interrupt.id), option=OPTION_APPROVE)
    )

    assert resolved is interrupt
    assert (interrupt.status, interrupt.resolved_at) == (InterruptStatus.RESOLVED, NOW)
    assert run.status is RunStatus.RUNNING
    assert runs.locked_ids == [run.id]
    [decision] = interrupts.decisions
    assert (decision.interrupt_id, decision.decided_by, decision.option) == (
        interrupt.id,
        user_id,
        OPTION_APPROVE,
    )


async def test_an_answer_to_a_run_that_does_not_wait_is_refused() -> None:
    run = _run(status=RunStatus.RUNNING)
    interrupt = _interrupt(run.id)

    with pytest.raises(AppError) as raised:
        await _resumption(
            InMemoryRunRepository(run), InMemoryInterruptRepository(interrupt)
        ).resume(run.id, UserId(uuid4()), InterruptAnswer(interrupt_id=str(interrupt.id)))

    assert (raised.value.code, raised.value.detail) == (
        ErrorCode.INVALID_STATE,
        messages.RUN_NOT_IN_REVIEW,
    )


# The id of an interrupt that waits in another run.
OTHER_INTERRUPT_ID = UUID("00000000-0000-0000-0000-000000000001")
UNKNOWN_INTERRUPT_ID = UUID("00000000-0000-0000-0000-000000000002")


@pytest.mark.parametrize(
    "interrupt_id", ["not-an-id", str(UNKNOWN_INTERRUPT_ID), str(OTHER_INTERRUPT_ID)]
)
async def test_an_answer_to_an_interrupt_that_is_not_one_of_the_run_is_not_found(
    interrupt_id: str,
) -> None:
    run = _run(status=RunStatus.INTERRUPTED)
    other = replace(_interrupt(RunId(uuid4())), id=OTHER_INTERRUPT_ID)

    with pytest.raises(AppError) as raised:
        await _resumption(InMemoryRunRepository(run), InMemoryInterruptRepository(other)).resume(
            run.id, UserId(uuid4()), InterruptAnswer(interrupt_id=interrupt_id)
        )

    assert (raised.value.code, raised.value.detail) == (
        ErrorCode.NOT_FOUND,
        messages.INTERRUPT_NOT_FOUND,
    )


async def test_an_answer_to_an_interrupt_already_resolved_is_refused() -> None:
    run = _run(status=RunStatus.INTERRUPTED)
    interrupt = _interrupt(run.id, status=InterruptStatus.RESOLVED)

    with pytest.raises(AppError) as raised:
        await _resumption(
            InMemoryRunRepository(run), InMemoryInterruptRepository(interrupt)
        ).resume(run.id, UserId(uuid4()), InterruptAnswer(interrupt_id=str(interrupt.id)))

    assert (raised.value.code, raised.value.detail) == (
        ErrorCode.INVALID_STATE,
        messages.RUN_NOT_AT_INTERRUPT,
    )


async def test_an_answer_that_breaks_the_rules_names_each_field_and_changes_nothing() -> None:
    run = _run(status=RunStatus.INTERRUPTED)
    interrupt = _interrupt(run.id)
    interrupts = InMemoryInterruptRepository(interrupt)
    answer = InterruptAnswer(
        interrupt_id=str(interrupt.id),
        option=OPTION_REVISE,
    )

    with pytest.raises(AppError) as raised:
        await _resumption(InMemoryRunRepository(run), interrupts).resume(
            run.id, UserId(uuid4()), answer
        )

    assert raised.value.code is ErrorCode.VALIDATION_FAILED
    assert [problem["field"] for problem in raised.value.errors] == ["feedback"]
    assert (interrupt.status, run.status, interrupts.decisions) == (
        InterruptStatus.PENDING,
        RunStatus.INTERRUPTED,
        [],
    )


async def test_an_answer_without_budget_left_resumes_nothing() -> None:
    run = _run(status=RunStatus.INTERRUPTED)
    interrupt = _interrupt(run.id)
    interrupts = InMemoryInterruptRepository(interrupt)

    with pytest.raises(AppError) as raised:
        await _resumption(
            InMemoryRunRepository(run), interrupts, budget=FakeMonthlyBudget(exceeded=True)
        ).resume(
            run.id,
            UserId(uuid4()),
            InterruptAnswer(interrupt_id=str(interrupt.id), option=OPTION_APPROVE),
        )

    assert raised.value.code is ErrorCode.BUDGET_EXCEEDED
    assert (interrupt.status, run.status, interrupts.decisions) == (
        InterruptStatus.PENDING,
        RunStatus.INTERRUPTED,
        [],
    )
