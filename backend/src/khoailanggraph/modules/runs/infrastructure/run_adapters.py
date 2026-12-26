"""What the operations of the runs need from outside the module, filled with the session of a
request: the thread of a run, the budget of the month and the settings of a retry."""

from __future__ import annotations

from types import MappingProxyType
from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.adapters import projects_facade
from khoailanggraph.modules.runs.application.ports import (
    MonthlyBudget,
    RetrySettings,
    RetrySettingsResolution,
    ThreadOfRun,
    WaitingMessage,
)
from khoailanggraph.modules.runs.infrastructure import config as run_config
from khoailanggraph.modules.threads import MessageId, ThreadStage
from khoailanggraph.modules.threads.adapters import async_thread_message_store, threads_facade

if TYPE_CHECKING:
    from collections.abc import Collection
    from uuid import UUID

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.runs.application.run_config_resolution import RunPolicy
    from khoailanggraph.modules.runs.domain.run import Run
    from khoailanggraph.modules.usage import BudgetCheck
    from khoailanggraph.shared.kernel.aggregate_ids import ThreadId
    from khoailanggraph.shared.kernel.stage_name import StageName
    from khoailanggraph.shared.types.user_id import UserId


class SqlThreadOfRun(ThreadOfRun):
    """The thread of a run, changed in the transaction of the request."""

    def __init__(self, db: AsyncSession) -> None:
        self._db = db

    async def record_stage(self, thread_id: ThreadId, stage: StageName) -> None:
        """Keep the stage that the latest run of the thread reached."""
        await async_thread_message_store(self._db).writes.record_stage(
            thread_id, ThreadStage(stage)
        )

    async def waiting_messages(self, thread_id: ThreadId) -> list[WaitingMessage]:
        """See the port."""
        pending = await async_thread_message_store(self._db).reads.pending_messages(thread_id)
        return [WaitingMessage(id=message.id, run_id=message.run_id) for message in pending]

    async def undeliver_messages(self, message_ids: Collection[UUID]) -> None:
        """See the port."""
        await async_thread_message_store(self._db).deliveries.mark_undelivered(
            [MessageId(message_id) for message_id in message_ids]
        )


class UsageMonthlyBudget(MonthlyBudget):
    """The budget of the month of a user, as the usage checks it."""

    def __init__(self, check: BudgetCheck) -> None:
        self._check = check

    async def ensure_left(self, user_id: UserId) -> None:
        """Raise `budget_exceeded` when the month of the user has no budget left."""
        await self._check.ensure_left(user_id)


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
            choices=choices,
        )
