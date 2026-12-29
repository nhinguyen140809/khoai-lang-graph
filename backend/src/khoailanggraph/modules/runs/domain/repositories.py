"""What the runs need to keep and find their runs and the interrupts of a run; the infrastructure
implements it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from khoailanggraph.modules.runs.domain.interrupt import Interrupt, ReviewDecision
    from khoailanggraph.modules.runs.domain.run import NewRun, Run
    from khoailanggraph.modules.runs.domain.run_step import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId
    from khoailanggraph.shared.kernel.stage_name import StageName


class RunRepository(Protocol):
    """The runs, in the transaction of the caller."""

    async def by_id(self, run_id: RunId) -> Run | None:
        """The run with this id; None when there is none."""
        ...

    async def locked(self, run_id: RunId) -> Run | None:
        """The run as it is now, under the lock of its thread: nothing else starts, ends or
        resumes it until the transaction of the caller ends. None when there is none."""
        ...

    async def has_unfinished_run_in_project(self, project_id: ProjectId) -> bool:
        """Whether a run of the project is queued, running or waiting for a review."""
        ...

    async def stage_of_step(self, run_id: RunId, step_id: UUID) -> StageName | None:
        """The stage of a step of the run; None for a step that is not one of the run."""
        ...

    async def start(self, new_run: NewRun) -> Run | None:
        """Keep a new run with the next number of its thread, whatever other requests do
        meanwhile; None when the thread already has an unfinished run of the workflow."""
        ...

    async def save(self, run: Run) -> None:
        """Keep the changes of the life of a run: its status and when it finished."""
        ...


class InterruptRepository(Protocol):
    """The interrupts of the runs and the answers to them, in the transaction of the caller."""

    async def by_id(self, interrupt_id: UUID) -> Interrupt | None:
        """The interrupt with this id; None when there is none."""
        ...

    async def pending_of_run(self, run_id: RunId) -> Sequence[Interrupt]:
        """The interrupts of the run that wait for an answer."""
        ...

    async def save(self, interrupt: Interrupt) -> None:
        """Keep the changes of an interrupt: its status and when it was resolved."""
        ...

    async def add_decision(self, decision: ReviewDecision) -> None:
        """Keep the answer of the user to an interrupt."""
        ...


class WaitingStepRepository(Protocol):
    """The steps that wait for the user, in the transaction of the caller."""

    async def waiting_of_run(self, run_id: RunId) -> Sequence[RunStep]:
        """The steps of the run that asked the user and wait for the answer."""
        ...

    async def save(self, step: RunStep) -> None:
        """Keep how the step stands now."""
        ...
