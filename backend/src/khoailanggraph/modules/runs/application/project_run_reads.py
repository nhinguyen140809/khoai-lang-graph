"""How the runs of a project stand, read with the session of a request: the last run of a
workflow, why it failed, and the review that waits for the user."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from khoailanggraph.modules.runs.domain.interrupt import Interrupt
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.modules.runs.domain.run_step import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId


class ProjectRunReads(Protocol):
    """The runs of the projects, read only."""

    async def latest_run(self, project_id: ProjectId, workflow_name: str) -> Run | None:
        """The run of the workflow in the project that was created last; None before the first."""
        ...

    async def has_review_waiting(self, project_id: ProjectId) -> bool:
        """Whether a run of the project waits at an interrupt for the answer of the user."""
        ...

    async def last_failed_step(self, run_id: RunId) -> RunStep | None:
        """The step of the run that failed last; None when no step failed."""
        ...

    async def pending_review(self, run_id: RunId) -> Interrupt | None:
        """The interrupt of the run that waits for an answer, the newest one first; None when
        none waits."""
        ...
