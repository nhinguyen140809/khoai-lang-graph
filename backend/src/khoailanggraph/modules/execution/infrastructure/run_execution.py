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
`RunCallHooks` runs the call guards (the time of the step, the cost of the run, the budget of the
month) before a model call, then adds usage.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session  # noqa: TC002 - runtime type of the session factory

from khoailanggraph.modules import workflow
from khoailanggraph.modules.accounts import sync_accounts_facade
from khoailanggraph.modules.execution.infrastructure.call_guards import (
    MonthBudgetGuard,
    RunCostGuard,
    StepTimeGuard,
)
from khoailanggraph.modules.execution.infrastructure.call_hooks import RunCallHooks
from khoailanggraph.modules.execution.infrastructure.change_sets import run_unit_of_work
from khoailanggraph.modules.execution.infrastructure.graph_walker import GraphWalker
from khoailanggraph.modules.execution.infrastructure.journal import RunJournal
from khoailanggraph.modules.execution.infrastructure.model_clients import HookedModelClients
from khoailanggraph.modules.execution.infrastructure.run_json import run_json_bytes
from khoailanggraph.modules.execution.infrastructure.run_walk import RunWalk
from khoailanggraph.modules.execution.infrastructure.sql_directive_sink import SqlDirectiveSink
from khoailanggraph.modules.execution.infrastructure.starting_state import StartingState
from khoailanggraph.modules.execution.infrastructure.step_execution import (
    NodeReturn,
    StepExecution,
)
from khoailanggraph.modules.execution.infrastructure.step_guards import (
    CancelGuard,
    MessageGuard,
    StepGuard,
    StepLimitGuard,
    Verdict,
    verdict_of,
)
from khoailanggraph.modules.execution.infrastructure.tool_calls import call_tool
from khoailanggraph.modules.execution.infrastructure.tracing import walk_trace
from khoailanggraph.modules.execution.infrastructure.uploaded_hits import uploaded_documents_as_hits
from khoailanggraph.modules.model_access import usage_of, zero_usage
from khoailanggraph.modules.projects import (
    sync_projects_facade,
)
from khoailanggraph.modules.runs import ExecutionConfig
from khoailanggraph.modules.runs.infrastructure import config as run_config_rules
from khoailanggraph.modules.runs.infrastructure import service
from khoailanggraph.modules.runs.infrastructure import usage as run_usage_totals
from khoailanggraph.modules.runs.infrastructure.locking import lock_run
from khoailanggraph.modules.runs.infrastructure.tables import RunRow, RunStepRow
from khoailanggraph.modules.threads import MessageDelivery, ThreadStage
from khoailanggraph.modules.threads.infrastructure.history import history_line, latest_messages
from khoailanggraph.modules.threads.infrastructure.sequence import lock_thread
from khoailanggraph.modules.threads.infrastructure.tables import ThreadRow
from khoailanggraph.modules.workflow import (
    NodeId,
    REState,
    RunContext,
    StepStatus,
)
from khoailanggraph.shared.database.db import make_sync_session_factory
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.database.numbering import NotNumberedError
from khoailanggraph.shared.random_ids import UUID, new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import ProjectId, RunId
from khoailanggraph.shared.types.errors import ErrorCode, run_code_of
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from sqlalchemy import Engine

    from khoailanggraph.modules.execution.infrastructure.job_dependencies import RunJobDependencies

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
            run = lock_run(session, self.run_id)
            if run is None or run.status not in {RunStatus.QUEUED, RunStatus.RUNNING}:
                return None
            thread = session.get_one(ThreadRow, run.thread_id)
            projects = sync_projects_facade(session)
            config = read_object(run.run_config_json)
            project = projects.project_of_any_owner(run.project_id)
            if project is None:
                msg = "the project of the run is missing or deleted"
                raise ValueError(msg)
            month_budget, month_before = self._month_budget(session, run)
            journal = RunJournal(session, run_id=run.id, thread_id=thread.id)
            changes = run_unit_of_work(session).change_set()
            run.status = RunStatus.RUNNING
            run.started_at = run.started_at or utcnow()
            with walk_trace(run, is_resumed=resume_interrupt is not None) as trace:
                self.walk = RunWalk(
                    session=session,
                    run=run,
                    thread=thread,
                    project=project,
                    projects=projects,
                    journal=journal,
                    changes=changes,
                    trace=trace,
                    config=config,
                    limits=ExecutionConfig.model_validate(config),
                    run_usage=usage_of(run.usage_json),
                    month_before=month_before,
                    month_budget=month_budget,
                )
                self.steps = StepExecution(self.walk)
                try:
                    # What the starting state writes is committed with the first step, so a walk
                    # that stops between the two leaves nothing that the next walk would write
                    # again.
                    self._walk(StartingState(self.walk).build(resume_interrupt))
                except Exception as exc:  # noqa: BLE001 - older than the rule
                    session.rollback()
                    self._fail_unexpected(exc)
                    trace.fail(exc)
            return self._finish()

    def _month_budget(self, session: Session, run: RunRow) -> tuple[float | None, float]:
        """What the user who started the run may spend in a month, and what they spent this month
        in other runs."""
        budget = sync_accounts_facade(session).monthly_budget_usd(run.started_by)
        runs = self.dependencies.runs
        month_budget = runs.default_monthly_budget_usd if budget is None else budget
        return month_budget, run_usage_totals.spent_beside(session, run)

    def _walk(self, state: REState) -> None:
        run = self.walk.run
        graph = workflow.graph_of(run.workflow_name, run.workflow_version)
        walker = GraphWalker(graph, self.walk.limits.max_steps)
        context = self._run_context()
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

    def _run_context(self) -> RunContext:
        dependencies = self.dependencies
        return RunContext(
            run_id=str(self.walk.run.id),
            changes=self.walk.changes,
            keep_result=self.walk.results.append,
            note_stream=self.walk.journal.add_notes,
            directive_sink=SqlDirectiveSink(
                self.walk.session,
                lambda: self.steps.step.id if self.steps.step is not None else None,
            ),
            pending_messages=self.walk.pending_for_router,
            message_history=self._message_history(),
            max_interview_messages=dependencies.runs.history_max_interview_messages,
            decisions=dependencies.decisions,
            limits=dependencies.agents,
            model_clients=HookedModelClients(
                dependencies.model_clients(),
                self.walk.limits.models,
                RunCallHooks(
                    self.walk,
                    self.steps,
                    dependencies.agents.max_notes_per_answer,
                    [
                        StepTimeGuard(self.steps, dependencies.runs.step_timeout),
                        RunCostGuard(self.walk),
                        MonthBudgetGuard(self.walk),
                    ],
                ),
            ),
            research_search=self.tool(
                "research_search",
                dependencies.new_document_search().search,
                lambda queries, options=None: {
                    "queries": list(queries),
                    **({"options": dict(options)} if options else {}),
                },
            ),
            uploaded_documents=self.tool(
                "project_documents",
                lambda project_id: uploaded_documents_as_hits(
                    self.engine, ProjectId(UUID(str(project_id)))
                ),
                lambda project_id: {"project_id": str(project_id)},
            ),
        )

    def _message_history(self) -> list[str]:
        """The last messages of the thread before the ones the router reads now, oldest first."""
        runs = self.dependencies.runs
        waiting = {entry["id"] for entry in self.walk.pending_for_router}
        latest = latest_messages(self.walk.thread.id, runs.history_max_messages + len(waiting))
        rows = [row for row in self.walk.session.scalars(latest) if str(row.id) not in waiting]
        return [
            history_line(row, runs.history_max_message_chars)
            for row in reversed(rows[: runs.history_max_messages])
        ]

    def tool[**P, R](
        self, name: str, call: Callable[P, R], describe: Callable[P, Mapping[str, object]]
    ) -> Callable[P, R]:
        """A tool of the run: each call is an event, and it may take only so long."""

        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            described = describe(*args, **kwargs)
            step = self.steps.step
            if step is not None:
                self.walk.journal.tell(
                    RunEventType.TOOL_CALL,
                    {"node": step.node, "step_id": str(step.id), "tool": name, "args": described},
                )
                self.walk.commit()
            return call_tool(
                name, described, self.dependencies.runs.tool_timeout, partial(call, *args, **kwargs)
            )

        return run

    def _fail_unexpected(self, exc: Exception) -> None:
        self.walk.run = self.walk.session.get_one(RunRow, self.run_id)
        if self.steps.step is not None:
            step = self.walk.session.get(RunStepRow, self.steps.step.id)
            if step is not None:
                step.status = StepStatus.FAILED
                step.error = str(exc)
                step.finished_at = utcnow()
        self.walk.failure = (run_code_of(exc), f"run executor: {exc}")

    def _finish(self) -> RunId | None:
        """Close the walk: a pause, a cancel, a failure or a success; the run the pending messages
        of the thread start when this one succeeded."""
        session = self.walk.session
        session.execute(lock_thread(self.walk.thread.id))
        run = session.get(RunRow, self.run_id, populate_existing=True)
        if run is None:
            return None
        self.walk.run = run
        if run.status == RunStatus.CANCELLED:
            self._end_thread()
            session.commit()
            return None
        if self.walk.paused:
            run.status = RunStatus.INTERRUPTED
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
        run.status = RunStatus.FAILED if failed else RunStatus.SUCCEEDED
        run.finished_at = utcnow()
        run.usage_json = run_json_bytes(self.walk.run_usage)
        journal = self.walk.journal
        journal.step_id = None
        if failed and self.walk.failure is not None:
            run.error_code, run.error_message = self.walk.failure
            run.error_stage = run.current_stage
            journal.emit(
                RunEventType.ERROR,
                {"message": run.error_message, "code": run.error_code, "stage": run.error_stage},
            )
        journal.emit(RunEventType.DONE, {"status": run.status})
        self._end_thread()
        follow_up = self._start_follow_up() if run.status == RunStatus.SUCCEEDED else None
        if follow_up is not None and self.start_next is not None:
            self.start_next(session, follow_up)
        if run.status == RunStatus.FAILED:
            self._undeliver_pending()
        self.walk.commit()
        return follow_up

    def _end_thread(self) -> None:
        self.walk.thread.current_stage = ThreadStage(self.walk.run.current_stage)

    def _undeliver_pending(self) -> None:
        for message in self.walk.pending_messages():
            message.delivery = MessageDelivery.UNDELIVERED

    def _start_follow_up(self) -> RunId | None:
        """Messages left pending by a run that succeeded start the next run together.

        A request may have started a run of the thread meanwhile, and the database refuses a second
        unfinished run of the workflow: the messages then wait for that run, as they would have
        if they had come after it. They also stay pending when the new run gets no number.
        """
        waiting = self.walk.pending_messages()
        if not waiting:
            return None
        try:
            run = service.create_run_sync(
                self.walk.session,
                self.walk.thread.id,
                lambda number: RunRow(
                    id=new_id(),
                    thread_id=self.walk.thread.id,
                    project_id=self.walk.project.id,
                    number=number,
                    started_by=self.walk.run.started_by,
                    workflow_name=self.walk.run.workflow_name,
                    workflow_version=self.walk.run.workflow_version,
                    status=RunStatus.QUEUED,
                    current_stage=workflow.stage_names.INTENT_ROUTING,
                    run_config_json=self.walk.run.run_config_json,
                    input_json=run_json_bytes(
                        run_config_rules.choices_input(
                            run_config_rules.choices_of(self.walk.run.input_json)
                        )
                    ),
                    usage_json=run_json_bytes(zero_usage()),
                ),
            )
        except service.RunConflictError as conflict:
            for message in waiting:
                message.run_id = conflict.existing.id
            return None
        except NotNumberedError:
            return None
        for message in waiting:
            message.delivery = MessageDelivery.STARTED_RUN
            message.run_id = run.id
        return run.id
