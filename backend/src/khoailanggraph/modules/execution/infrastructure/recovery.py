"""The recovery of the runs whose process stopped, over a session: the stores that the rule of
`run_recovery` works with, and the rewind of the documents of a project."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.application.ports import RunRewind
from khoailanggraph.modules.execution.application.run_recovery import (
    StoppedRunDependencies,
    runs_to_start_again,
)
from khoailanggraph.modules.execution.infrastructure import restore
from khoailanggraph.modules.runs.adapters import run_event_log, run_step_store, run_store
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.database.origin import Actor, Origin
from khoailanggraph.shared.system_clock import utcnow

if TYPE_CHECKING:
    from sqlalchemy import Engine
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.runs import RunStep, RunStore
    from khoailanggraph.shared.types.aggregate_ids import ProjectId, RunId, UserId


def recover_runs(engine: Engine) -> list[RunId]:
    """End the runs that were `running` when the app stopped, and return the ones that were
    `queued`, to be started; see `runs_to_start_again`."""
    with make_sync_session_factory(engine)() as session:
        queued = runs_to_start_again(stopped_run_dependencies(session))
        session.commit()
    return queued


def stopped_run_dependencies(
    session: Session, runs: RunStore | None = None
) -> StoppedRunDependencies:
    """The stores and the clock of the recovery in `session`; `runs` when the caller holds them
    already."""
    return StoppedRunDependencies(
        runs=run_store(session) if runs is None else runs,
        steps=run_step_store(session),
        events=run_event_log(session),
        thread_messages=thread_message_store(session),
        costs=sync_cost_ledger(session),
        rewind=SqlRunRewind(session),
        clock=utcnow,
    )


class SqlRunRewind(RunRewind):
    """The rewind of the documents of a project, in the session of a walk."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def bring_back_before(
        self, step: RunStep, project_id: ProjectId, by_user: UserId | None = None
    ) -> None:
        """Set the documents of the project back to how they were before `step` ran."""
        by = (
            Origin.of_agent(run_id=step.run_id, step_id=step.id)
            if by_user is None
            else Origin(actor=Actor.USER, user_id=by_user, run_id=step.run_id)
        )
        restore.bring_back(self._session, project_id, step, by)
