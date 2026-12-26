"""The execution of a run: walks the workflow of a run, one step at a time, and records every step.

Each step is stored as it ends: the step row with its usage, the items it produced and the workflow
state after it, the events of the stream, and the interrupt of a checkpoint that waits for the
user. Because the state after every step is stored, nothing has to stay alive while a run waits:

- a **start** walks from the entry rule of the workflow (the planner for the first run of a
  project, the intent router for every later run);
- a **resume** builds the state after a checkpoint from the decision of the user and walks on from
  the node that the chosen option leads to;
- a **retry** walks from the state saved before a step of another run.

Before each step the guards check the run for a cancel, the step limit and the messages that the
user sent meanwhile; a message that waits is handed to the intent router before the next node.
`RunContextFactory` builds what the nodes are handed.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session  # noqa: TC002 - runtime type of the session factory

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.graph_walker import GraphWalker, NodeReturn
from khoailanggraph.modules.execution.application.run_walk import RunWalk
from khoailanggraph.modules.execution.application.starting_state import StartingState
from khoailanggraph.modules.execution.application.step_execution import StepExecution
from khoailanggraph.modules.execution.application.step_guards import (
    CancelGuard,
    MessageGuard,
    StepGuard,
    StepLimitGuard,
    Verdict,
    verdict_of,
)
from khoailanggraph.modules.execution.infrastructure.change_sets import run_unit_of_work
from khoailanggraph.modules.execution.infrastructure.journal import SqlRunJournal
from khoailanggraph.modules.execution.infrastructure.recovery import SqlRunRewind
from khoailanggraph.modules.execution.infrastructure.run_context_factory import RunContextFactory
from khoailanggraph.modules.execution.infrastructure.step_results import (
    SessionWalkTransaction,
    SqlChangeSetStore,
    SqlStepResultStore,
)
from khoailanggraph.modules.execution.infrastructure.tracing import walk_trace
from khoailanggraph.modules.projects.adapters import sync_projects_facade
from khoailanggraph.modules.runs import ExecutionConfig, UnfinishedRunExistsError
from khoailanggraph.modules.runs.adapters import (
    interrupt_store,
    run_directive_sink,
    run_event_log,
    run_step_store,
    run_store,
    sync_usage_of_run,
)
from khoailanggraph.modules.threads import ThreadStage
from khoailanggraph.modules.threads.adapters import thread_message_store
from khoailanggraph.modules.usage import BudgetPeriod
from khoailanggraph.modules.usage.adapters import sync_budget_repository, sync_cost_ledger
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.database.numbering import NotNumberedError
from khoailanggraph.shared.random_ids import UUID, new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import RunId
from khoailanggraph.shared.types.errors import ErrorCode, run_code_of
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy import Engine

    from khoailanggraph.modules.execution.infrastructure.job_dependencies import RunJobDependencies
    from khoailanggraph.modules.runs import Run
    from khoailanggraph.modules.workflow import (
        NodeId,
        REState,
    )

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
    # The session of the walk, and its journal as the stores of the artifacts take it.
    session: Session = field(init=False)
    journal: SqlRunJournal = field(init=False)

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
                session, run_id=run.id, thread_id=run.thread_id, step_store=steps
            )
            self.session, self.journal = session, journal
            changes = run_unit_of_work(session).change_set()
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
                    result_store=SqlStepResultStore(session, journal, trace),
                    changes=changes,
                    trace=trace,
                    config=config,
                    limits=ExecutionConfig.model_validate(config),
                    run_usage=sync_usage_of_run(session, run.id),
                    costs=sync_cost_ledger(session),
                    month_budget=month_budget,
                )
                self.steps = StepExecution(self.walk)
                try:
                    # What the starting state writes is committed with the first step, so a walk
                    # that stops between the two leaves nothing that the next walk would write
                    # again.
                    self._walk(
                        StartingState(
                            self.walk,
                            SqlRunRewind(session),
                            SqlChangeSetStore(session, journal),
                            run_directive_sink(session),
                        ).build(resume_interrupt)
                    )
                except Exception as exc:  # noqa: BLE001 - older than the rule
                    session.rollback()
                    self._fail_unexpected(exc)
                    trace.fail(exc)
            return self._finish()

    def _month_budget(self, session: Session, run: Run) -> float | None:
        """What the user who started the run may spend in a month."""
        budget = sync_budget_repository(session).limit_usd_of(run.started_by, BudgetPeriod.MONTH)
        settings = self.dependencies.usage
        return settings.default_monthly_budget_usd if budget is None else budget

    def _walk(self, state: REState) -> None:
        run = self.walk.run
        graph = workflow.graph_of(run.workflow_name, run.workflow_version)
        walker = GraphWalker(graph, self.walk.limits.max_steps)
        context = RunContextFactory(
            self.engine, self.dependencies, self.walk, self.steps, self.session
        ).create()
        guards = self._guards()
        while True:
            self.walk.state = state
            verdict = walker.walk(
                state,
                context,
                node_starting=partial(self._node_starting, guards),
                node_returned=self._node_returned,
                state_reached=self._state_reached,
            )
            if verdict is not Verdict.REDIRECT:
                return
            state = self.walk.state.copy()
            state["start_at"] = INTENT_ROUTER

    def _guards(self) -> list[StepGuard]:
        return [
            CancelGuard(self.walk.cancelled),
            MessageGuard(self.walk.pending_messages),
            StepLimitGuard(
                lambda: self.walk.run.step_count, self.walk.limits.max_steps, self.walk.fail
            ),
        ]

    def _node_starting(self, guards: list[StepGuard], node: NodeId) -> Verdict:
        """A node is about to run: the guards before it, then its step."""
        verdict = verdict_of(guards, node)
        if verdict is Verdict.PROCEED:
            self.steps.begin(node)
        return verdict

    def _node_returned(self, returned: NodeReturn) -> None:
        self.steps.returned.update(returned)

    def _state_reached(self, state: REState) -> bool:
        """The graph reached a state: the step that led there ends. True stops the walk."""
        self.walk.state = state
        return self.steps.step is not None and self.steps.finish()

    def _fail_unexpected(self, exc: Exception) -> None:
        # The transaction rolled back: the run is read again as it was committed last.
        committed = self.walk.run_store.current(self.run_id)
        if committed is not None:
            self.walk.run = committed
        if self.steps.step is not None:
            step = self.walk.step_store.by_id(self.steps.step.id)
            if step is not None and step.is_running:
                step.fail(utcnow(), str(exc), step.produced)
                self.walk.step_store.save(step)
        self.walk.failure = (run_code_of(exc), f"run executor: {exc}")

    def _finish(self) -> RunId | None:
        """Close the walk: a pause, a cancel, a failure or a success; the run the pending messages
        of the thread start when this one succeeded."""
        session = self.session
        self.walk.thread_messages.writes.lock_thread(self.walk.thread_id)
        run = self.walk.reload_run()
        if run is None:
            return None
        if run.status == RunStatus.CANCELLED:
            self._end_thread()
            session.commit()
            return None
        if self.walk.paused:
            run.pause()
            self.walk.commit()
            return None
        current = self.walk.state
        final = RunStatus.SUCCEEDED if current is None else current["status"]
        failed = self.walk.failure is not None or final == RunStatus.FAILED
        if failed and self.walk.failure is None:
            error = None if current is None else current["error"]
            self.walk.failure = (
                ErrorCode.NODE_FAILED if error is None else error["code"],
                (error and error["message"]) or "the workflow failed",
            )
        journal = self.journal
        journal.step = None
        if failed and self.walk.failure is not None:
            code, message = self.walk.failure
            run.fail(utcnow(), code, message)
            journal.emit(
                RunEventType.ERROR,
                {"message": message, "code": code, "stage": run.current_stage},
            )
        else:
            run.succeed(utcnow())
        journal.emit(RunEventType.DONE, {"status": run.status})
        self._end_thread()
        # The run ends before the next one starts: a thread has one unfinished run of a workflow.
        self.walk.run_store.save(run)
        follow_up = self._start_follow_up() if run.status == RunStatus.SUCCEEDED else None
        if follow_up is not None and self.start_next is not None:
            self.start_next(session, follow_up)
        if run.status == RunStatus.FAILED:
            self._undeliver_pending()
        self.walk.commit()
        return follow_up

    def _end_thread(self) -> None:
        self.walk.thread_messages.writes.record_stage(
            self.walk.thread_id, ThreadStage(self.walk.run.current_stage)
        )

    def _undeliver_pending(self) -> None:
        waiting = [message.id for message in self.walk.pending_messages()]
        self.walk.thread_messages.deliveries.mark_undelivered(waiting)

    def _start_follow_up(self) -> RunId | None:
        """Messages left pending by a run that succeeded start the next run together.

        A request may have started a run of the thread meanwhile, and the database refuses a second
        unfinished run of the workflow: the messages then wait for that run, as they would have
        if they had come after it. They also stay pending when the new run gets no number.
        """
        waiting = self.walk.pending_messages()
        if not waiting:
            return None
        runs = self.walk.run_store
        follow_up = runs.follow_up_of(
            self.walk.run, RunId(new_id()), workflow.stage_names.INTENT_ROUTING
        )
        try:
            run = runs.start(follow_up)
        except UnfinishedRunExistsError as conflict:
            self.walk.thread_messages.deliveries.attach_to_run(
                [message.id for message in waiting], conflict.existing.id
            )
            return None
        except NotNumberedError:
            return None
        self.walk.thread_messages.deliveries.mark_started_run(
            [message.id for message in waiting], run.id
        )
        return run.id
