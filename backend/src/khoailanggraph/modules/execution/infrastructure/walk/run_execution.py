"""The execution of a run: walks the workflow of a run, one step at a time, and records every step.

Each step is stored as it ends, before the graph keeps the state after it in the thread of the run:
the step row with its usage, the items it produced and the workflow state after it, the events of
the stream, and the interrupt of a checkpoint that waits for the user. Because the state after
every step is kept, nothing has to stay alive while a run waits:

- a **start** walks from the entry rule of the workflow (the planner for the first run of a
  project, the intent router for every later run);
- a **resume** puts the decision of the user into the state that the review ended with and walks
  on from the node that the chosen option leads to;
- a **retry** walks a new thread from the state kept before a step of another run;
- a walk whose process stopped goes on from the last state that its thread kept.

This file opens the session of the walk and builds the stores of the walk over it; `WalkExecution`
walks the graph and ends the run, and `RunContextFactory` builds what the nodes are handed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session  # noqa: TC002 - runtime type of the session factory

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.resumption.starting_state import StartingState
from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
from khoailanggraph.modules.execution.application.walk.step_execution import StepExecution
from khoailanggraph.modules.execution.application.walk.walk_execution import WalkExecution
from khoailanggraph.modules.execution.infrastructure.recording.change_sets import run_unit_of_work
from khoailanggraph.modules.execution.infrastructure.recording.journal import SqlRunJournal
from khoailanggraph.modules.execution.infrastructure.recording.step_results import (
    SessionWalkTransaction,
    SqlChangeSetStore,
    SqlStepResultStore,
)
from khoailanggraph.modules.execution.infrastructure.recording.tracing import walk_trace
from khoailanggraph.modules.execution.infrastructure.run_context.run_context_factory import (
    RunContextFactory,
)
from khoailanggraph.modules.execution.infrastructure.run_recovery import SqlRunRewind
from khoailanggraph.modules.projects.adapters import sync_projects_facade
from khoailanggraph.modules.runs import ExecutionConfig
from khoailanggraph.modules.runs.adapters import (
    interrupt_store,
    memory_summary_store,
    run_directive_sink,
    run_event_log,
    run_step_store,
    run_store,
    sync_usage_of_run,
)
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.modules.usage import BudgetPeriod, effective_budget_usd
from khoailanggraph.modules.usage.adapters import sync_budget_repository, sync_cost_ledger
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.time.system_clock import monotonic_now, utcnow

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy import Engine

    from khoailanggraph.modules.execution.infrastructure.run_context.job_dependencies import (
        RunJobDependencies,
    )
    from khoailanggraph.modules.runs import Run
    from khoailanggraph.shared.ids.random_ids import UUID
    from khoailanggraph.shared.kernel.aggregate_ids import RunId

INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER


@dataclass
class RunExecution:
    """One walk of one run over its own database session."""

    engine: Engine
    run_id: RunId
    dependencies: RunJobDependencies
    # Called with the session of the walk, to refuse its commits once the run has another walker.
    guard: Callable[[Session], None] | None = None
    # Starts the run that the pending messages started, in the transaction that ends this one;
    # without it the caller walks that run next.
    start_next: Callable[[Session, RunId], None] | None = None
    walk: RunWalk = field(init=False)
    steps: StepExecution = field(init=False)

    def execute(self, resume_interrupt: UUID | None = None) -> RunId | None:
        """Walk the run to its end or to the next review; returns the run that the pending
        messages of the thread started when this one succeeded, if any."""
        factory = make_sync_session_factory(self.engine)
        with factory() as session:
            if self.guard is not None:
                self.guard(session)
            runs = run_store(session)
            run = runs.locked(self.run_id)
            if run is None or run.status not in {RunStatus.QUEUED, RunStatus.RUNNING}:
                return None
            projects = sync_projects_facade(session)
            config = dict(run.config)
            project = projects.project_of_any_owner(run.project_id)
            if project is None:
                msg = "the project of the run is missing or deleted"
                raise ValueError(msg)
            month_budget = self._month_budget(session, run)
            steps = run_step_store(session)
            journal = SqlRunJournal(
                session,
                run_id=run.id,
                thread_id=run.thread_id,
                step_store=steps,
                workflow_version=run.workflow_version,
            )
            artifacts = run_unit_of_work(session, run.workflow_version)
            run.begin_walk(utcnow())
            with walk_trace(
                run_id=run.id,
                thread_id=run.thread_id,
                project_id=run.project_id,
                workflow_name=run.workflow_name,
                is_resumed=resume_interrupt is not None,
            ) as trace:
                self.walk = RunWalk(
                    transaction=SessionWalkTransaction(session),
                    run_store=runs,
                    step_store=steps,
                    run=run,
                    thread_id=run.thread_id,
                    project=project,
                    projects=projects,
                    journal=journal,
                    interrupts=interrupt_store(session),
                    events=run_event_log(session),
                    thread_messages=thread_message_store(session),
                    result_store=SqlStepResultStore(session, journal, trace, run.workflow_version),
                    memory_summaries=memory_summary_store(session),
                    open_changes=artifacts.change_set,
                    trace=trace,
                    config=config,
                    limits=ExecutionConfig.model_validate(config),
                    run_usage=sync_usage_of_run(session, run.id),
                    costs=sync_cost_ledger(session),
                    month_budget=month_budget,
                    clock=utcnow,
                    new_id=new_id,
                    monotonic_clock=monotonic_now,
                )
                self.steps = StepExecution(self.walk)
                execution = self._walk_execution(session)
                try:
                    # What the starting state writes is committed with the first step, so a walk
                    # that stops between the two leaves nothing that the next walk would write
                    # again.
                    start = StartingState(
                        self.walk,
                        SqlRunRewind(session),
                        SqlChangeSetStore(session, journal, run.workflow_version),
                        run_directive_sink(session),
                        execution.checkpoints,
                    ).build(resume_interrupt)
                    context = RunContextFactory(
                        self.engine, self.dependencies, self.walk, self.steps, session
                    ).create()
                    execution.walk_from(start, context)
                except Exception as exc:  # noqa: BLE001 - older than the rule
                    session.rollback()
                    execution.fail_unexpected(exc)
                    trace.fail(exc)
                # A walk that waits for the user keeps the calls of the step that asked, which the
                # answer resumes; a walk that ended without its process stopping has no step to
                # run again, and a retry calls again.
                if not self.walk.paused:
                    self.dependencies.call_results.forget(run.id)
            return execution.finish()

    def _walk_execution(self, session: Session) -> WalkExecution:
        """The walk of the run over the graph of its workflow and version."""
        run = self.walk.run
        graphs = self.dependencies.graphs
        start_next = self.start_next
        return WalkExecution(
            self.walk,
            self.steps,
            graphs.graph_of(run.workflow_name, run.workflow_version),
            graphs.checkpoints_of(run.workflow_name, run.workflow_version),
            None if start_next is None else partial(start_next, session),
        )

    def _month_budget(self, session: Session, run: Run) -> float | None:
        """What the user who started the run may spend in a month."""
        budget = sync_budget_repository(session).limit_usd_of(run.started_by, BudgetPeriod.MONTH)
        return effective_budget_usd(budget, self.dependencies.usage.default_monthly_budget_usd)
