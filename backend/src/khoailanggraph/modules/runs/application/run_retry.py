"""Starting a new run from a step of a run."""

from __future__ import annotations

from enum import StrEnum
from typing import TYPE_CHECKING

from khoailanggraph.modules.runs.domain import messages
from khoailanggraph.modules.runs.domain.run import NewRun
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.types.errors import field_invalid, run_already_active

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.runs.application.ports import (
        MonthlyBudget,
        RetrySettingsResolution,
    )
    from khoailanggraph.modules.runs.domain.repositories import RunRepository
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.shared.types.id_source import IdSource
    from khoailanggraph.shared.types.user_id import UserId


class RetryField(StrEnum):
    """A field of a retry that a problem may name."""

    FROM_STEP = "from_step_id"


# Part of RunService.
class RunRetry:
    """Starts a run of the same workflow version in the same thread, from a step of a run; the
    steps before it are not walked again."""

    def __init__(
        self,
        runs: RunRepository,
        *,
        budget: MonthlyBudget,
        settings: RetrySettingsResolution,
        new_id: IdSource,
    ) -> None:
        self._runs = runs
        self._budget = budget
        self._settings = settings
        self._new_id = new_id

    async def retry(self, run: Run, user_id: UserId, from_step_id: UUID) -> Run:
        """The queued run that retries `run` from the step `from_step_id`, with its settings
        resolved now from what the sender chose for `run`.

        A project with a run that is not finished raises `run_already_active`, also when another
        request starts one meanwhile; a step that is not one of `run` is a problem of the field
        `from_step_id`; a month with no budget left raises `budget_exceeded`."""
        if await self._runs.has_unfinished_run_in_project(run.project_id):
            raise run_already_active(messages.RUN_ALREADY_ACTIVE)
        stage = await self._runs.stage_of_step(run.id, from_step_id)
        if stage is None:
            raise field_invalid(field=RetryField.FROM_STEP, message=messages.NOT_A_STEP)
        await self._budget.ensure_left(user_id)
        settings = await self._settings.resolve(run, user_id)
        retry = await self._runs.start(
            NewRun(
                id=RunId(self._new_id()),
                thread_id=run.thread_id,
                project_id=run.project_id,
                started_by=user_id,
                workflow_name=run.workflow_name,
                workflow_version=run.workflow_version,
                current_stage=stage,
                config=settings.config,
                retry_of_run_id=run.id,
                retry_from_step_id=from_step_id,
                choices=settings.choices,
            )
        )
        if retry is None:
            raise run_already_active(messages.RUN_ALREADY_ACTIVE)
        return retry
