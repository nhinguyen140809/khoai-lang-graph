"""The runs and the interrupts in the database: the rows of `runs`, `interrupts` and
`human_decisions`, turned into the entities of the runs and back."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import func, select

from khoailanggraph.modules.runs.domain.interrupt import Interrupt, InterruptStatus
from khoailanggraph.modules.runs.domain.repositories import (
    InterruptRepository,
    RunRepository,
    WaitingStepRepository,
)
from khoailanggraph.modules.runs.domain.run import UNFINISHED_RUN_STATUSES, Run, RunFailure
from khoailanggraph.modules.runs.infrastructure import config as run_config
from khoailanggraph.modules.runs.infrastructure import service
from khoailanggraph.modules.runs.infrastructure.artifact_refs import ArtifactRef
from khoailanggraph.modules.runs.infrastructure.repositories.locking import lock_run
from khoailanggraph.modules.runs.infrastructure.repositories.run_step_rows import (
    run_step_of_row,
    write_step,
)
from khoailanggraph.modules.runs.infrastructure.tables import (
    HumanDecisionRow,
    InterruptRow,
    RunRow,
    RunStepRow,
)
from khoailanggraph.shared.database.json_bytes import (
    json_bytes,
    read_list,
    read_object,
    read_objects,
)
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.kernel.stage_name import StageName
from khoailanggraph.shared.kernel.step_status import StepStatus

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.runs.domain.interrupt import ReviewDecision
    from khoailanggraph.modules.runs.domain.run import NewRun
    from khoailanggraph.modules.runs.domain.run_step import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId


def run_of_row(row: RunRow) -> Run:
    """The run that a row keeps."""
    return Run(
        id=row.id,
        thread_id=row.thread_id,
        project_id=row.project_id,
        number=row.number,
        started_by=row.started_by,
        workflow_name=row.workflow_name,
        workflow_version=row.workflow_version,
        status=row.status,
        current_stage=row.current_stage,
        iteration_count=row.iteration_count,
        config=MappingProxyType(read_object(row.run_config_json)),
        retry_of_run_id=row.retry_of_run_id,
        failure=None
        if row.error_code is None
        else RunFailure(
            code=row.error_code,
            message=row.error_message,
            stage=row.error_stage,
        ),
        step_count=row.step_count,
        last_event_id=row.last_event_id,
        run_input=MappingProxyType(read_object(row.input_json)),
        started_at=row.started_at,
        finished_at=row.finished_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def interrupt_of_row(row: InterruptRow) -> Interrupt:
    """The interrupt that a row keeps."""
    return Interrupt(
        id=row.id,
        run_id=row.run_id,
        step_id=row.step_id,
        node=row.node,
        prompt=row.prompt,
        options=tuple(read_objects(row.options_json)),
        questions=tuple(read_objects(row.questions_json)),
        reviewed_artifact_ids=frozenset(
            UUID(ArtifactRef.model_validate(ref).artifact_id)
            for ref in read_list(row.artifacts_json)
        ),
        status=row.status,
        created_at=row.created_at,
        resolved_at=row.resolved_at,
    )


class SqlRunRepository(RunRepository):
    """The runs, read and changed with the session of a request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, run_id: RunId) -> Run | None:
        """The run with this id; None when there is none."""
        row = await self._db.get(RunRow, run_id)
        return None if row is None else run_of_row(row)

    async def locked(self, run_id: RunId) -> Run | None:
        """The run as it is now, under the lock of its thread."""
        row = await self._db.run_sync(lock_run, run_id)
        return None if row is None else run_of_row(row)

    async def has_unfinished_run_in_project(self, project_id: ProjectId) -> bool:
        """Whether a run of the project is queued, running or waiting for a review."""
        unfinished = (
            select(func.count())
            .select_from(RunRow)
            .where(RunRow.project_id == project_id, RunRow.status.in_(UNFINISHED_RUN_STATUSES))
        )
        return bool(await self._db.scalar(unfinished))

    async def stage_of_step(self, run_id: RunId, step_id: UUID) -> StageName | None:
        """The stage of a step of the run; None for a step that is not one of the run."""
        step = await self._db.get(RunStepRow, step_id)
        return None if step is None or step.run_id != run_id else StageName(step.stage)

    async def start(self, new_run: NewRun) -> Run | None:
        """Keep a new queued run with the next number of its thread; None when the thread already
        has an unfinished run of the workflow."""
        try:
            row = await service.create_run(
                self._db,
                new_run.thread_id,
                lambda number: RunRow(
                    id=new_run.id,
                    thread_id=new_run.thread_id,
                    project_id=new_run.project_id,
                    number=number,
                    started_by=new_run.started_by,
                    workflow_name=new_run.workflow_name,
                    workflow_version=new_run.workflow_version,
                    status=RunStatus.QUEUED,
                    current_stage=new_run.current_stage,
                    run_config_json=json_bytes(dict(new_run.config)),
                    retry_of_run_id=new_run.retry_of_run_id,
                    input_json=json_bytes(run_config.run_input_of(new_run)),
                ),
            )
        except service.RunConflictError:
            return None
        await self._db.refresh(row)
        return run_of_row(row)

    async def save(self, run: Run) -> None:
        """Keep the status of the run, when it finished, and the last event it wrote."""
        row = await self._db.get_one(RunRow, run.id)
        row.status = run.status
        row.finished_at = run.finished_at
        row.last_event_id = run.last_event_id
        row.updated_at = run.updated_at
        await self._db.flush()


class SqlInterruptRepository(InterruptRepository):
    """The interrupts and the answers to them, read and changed with the session of a request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def by_id(self, interrupt_id: UUID) -> Interrupt | None:
        """The interrupt with this id; None when there is none."""
        row = await self._db.get(InterruptRow, interrupt_id)
        return None if row is None else interrupt_of_row(row)

    async def pending_of_run(self, run_id: RunId) -> Sequence[Interrupt]:
        """The interrupts of the run that wait for an answer."""
        rows = await self._db.scalars(
            select(InterruptRow).where(
                InterruptRow.run_id == run_id, InterruptRow.status == InterruptStatus.PENDING
            )
        )
        return [interrupt_of_row(row) for row in rows.all()]

    async def save(self, interrupt: Interrupt) -> None:
        """Keep the status of the interrupt and when it was resolved."""
        row = await self._db.get_one(InterruptRow, interrupt.id)
        row.status = interrupt.status
        row.resolved_at = interrupt.resolved_at
        await self._db.flush()

    async def add_decision(self, decision: ReviewDecision) -> None:
        """Keep the answer of the user to an interrupt."""
        self._db.add(
            HumanDecisionRow(
                id=decision.id,
                interrupt_id=decision.interrupt_id,
                run_id=decision.run_id,
                decided_by=decision.decided_by,
                option=decision.option,
                feedback=decision.feedback,
                answers_json=json_bytes(
                    {key: dict(answer) for key, answer in decision.answers.items()}
                ),
                created_at=decision.created_at,
            )
        )
        await self._db.flush()


class SqlWaitingStepRepository(WaitingStepRepository):
    """The steps that wait for the user, read and changed with the session of a request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def waiting_of_run(self, run_id: RunId) -> Sequence[RunStep]:
        """See the port."""
        rows = await self._db.scalars(
            select(RunStepRow).where(
                RunStepRow.run_id == run_id, RunStepRow.status == StepStatus.WAITING
            )
        )
        return [run_step_of_row(row) for row in rows.all()]

    async def save(self, step: RunStep) -> None:
        """See the port."""
        write_step(await self._db.get_one(RunStepRow, step.id), step)
        await self._db.flush()
