"""The recovery of the runs whose process stopped, over a session: the stores that the rule of
`run_recovery` works with, and the rewind of the documents of a project to before a step."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts import Actor, Origin
from khoailanggraph.modules.artifacts.adapters import restore_documents_before_steps
from khoailanggraph.modules.execution.application.resumption.run_recovery import (
    StoppedRunDependencies,
    runs_to_start_again,
)
from khoailanggraph.modules.execution.application.walk.ports import RunRewind
from khoailanggraph.modules.runs.adapters import (
    interrupt_store,
    memory_summary_store,
    run_event_log,
    run_step_store,
    run_store,
)
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.modules.trace_links.adapters import remove_links_of_steps
from khoailanggraph.modules.usage.adapters import sync_cost_ledger
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.time.system_clock import utcnow

if TYPE_CHECKING:
    from sqlalchemy import Engine
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.runs import RunStep
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId, RunId
    from khoailanggraph.shared.types.user_id import UserId


def recover_runs(engine: Engine) -> list[RunId]:
    """End the runs that were `running` when the app stopped, and return the ones that were
    `queued`, to be started; see `runs_to_start_again`."""
    with make_sync_session_factory(engine)() as session:
        queued = runs_to_start_again(stopped_run_dependencies(session))
        session.commit()
    return queued


def stopped_run_dependencies(session: Session) -> StoppedRunDependencies:
    """The stores and the clock of the recovery in `session`."""
    return StoppedRunDependencies(
        runs=run_store(session),
        interrupts=interrupt_store(session),
        steps=run_step_store(session),
        events=run_event_log(session),
        thread_messages=thread_message_store(session),
        costs=sync_cost_ledger(session),
        rewind=SqlRunRewind(session),
        clock=utcnow,
    )


class SqlRunRewind(RunRewind):
    """The rewind of the documents of a project, in the session of a walk. The steps after the
    chosen one changed documents that the state saved before it knows nothing about, so before the
    walk starts again the documents are set back to how they were before those steps, and the
    trace links that those steps wrote are removed."""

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
        later = run_step_store(self._session).step_ids_from(step.run_id, step.sequence)
        restore_documents_before_steps(self._session, project_id, later, by)
        # The links that a replayed step wrote describe documents that were put back. A link that a
        # later step removed is not brought back, because a link keeps no record of the step that
        # removed it; the coverage view reports the gap instead.
        remove_links_of_steps(self._session, project_id, later)
        # A summary that a replayed step made covers a conversation that the step takes back.
        memory_summary_store(self._session).forget_created_in(later)
