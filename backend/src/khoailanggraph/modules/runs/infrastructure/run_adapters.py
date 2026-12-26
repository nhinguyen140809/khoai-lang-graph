"""What the operations of the runs need from outside the module, filled with the session of a
request: the thread of a run, the budget of the month and the settings of a retry."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.projects import projects_facade
from khoailanggraph.modules.runs.application.ports import (
    MonthlyBudget,
    RetrySettings,
    RetrySettingsResolution,
    ThreadOfRun,
)
from khoailanggraph.modules.runs.infrastructure import config as run_config
from khoailanggraph.modules.runs.infrastructure import service
from khoailanggraph.modules.threads import (
    ThreadStage,
    async_thread_message_store,
    threads_facade,
)

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.modules.runs.infrastructure.config import RunPolicy
    from khoailanggraph.modules.workflow import StageName
    from khoailanggraph.shared.settings import RunSettings
    from khoailanggraph.shared.types.aggregate_ids import ThreadId, UserId


class SqlThreadOfRun(ThreadOfRun):
    """The thread of a run, changed in the transaction of the request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def record_stage(self, thread_id: ThreadId, stage: StageName) -> None:
        """Keep the stage that the latest run of the thread reached."""
        await async_thread_message_store(self._db).writes.record_stage(
            thread_id, ThreadStage(stage)
        )

    async def undeliver_pending_messages(self, thread_id: ThreadId) -> None:
        """Mark the messages that waited for a run of the thread as not delivered."""
        await async_thread_message_store(self._db).deliveries.mark_pending_undelivered(thread_id)


class SettingsMonthlyBudget(MonthlyBudget):
    """The budget of the month of a user, from their own budget or the default of the settings."""

    def __init__(self, db: AsyncSession, settings: RunSettings) -> None:
        self._db = db
        self._settings = settings

    async def ensure_left(self, user_id: UserId) -> None:
        """Raise `budget_exceeded` when the month of the user has no budget left."""
        await service.ensure_budget(self._db, user_id, self._settings)


class PolicyRetrySettingsResolution(RetrySettingsResolution):
    """The settings of a retry, resolved by the policy of the user from the choices that the run it
    retries keeps in its input."""

    def __init__(self, db: AsyncSession, policy: RunPolicy) -> None:
        self._db = db
        self._policy = policy

    async def resolve(self, run: Run, user_id: UserId) -> RetrySettings:
        """The settings of a retry of the run by the user, in a thread and a project they open."""
        await threads_facade(self._db).open_thread(run.thread_id, user_id)
        project = await projects_facade(self._db).open_project(run.project_id, user_id)
        choices = run_config.choices_from_input(run.run_input)
        config = await self._policy.resolve_config(project, choices)
        return RetrySettings(
            config=MappingProxyType(config),
            choices_input=MappingProxyType(run_config.choices_input(choices)),
        )
