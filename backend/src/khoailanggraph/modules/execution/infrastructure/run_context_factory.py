"""What the nodes of a walk are handed: the context of the run, with its models behind the call
guards and its tools behind the events and the time limit of a tool call.

`RunCallHooks` runs the call guards (the time of the step, the cost of the run, the budget of the
month) before a model call, then adds usage.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.infrastructure.call_guards import (
    MonthBudgetGuard,
    RunCostGuard,
    StepTimeGuard,
)
from khoailanggraph.modules.execution.infrastructure.call_hooks import RunCallHooks
from khoailanggraph.modules.execution.infrastructure.model_clients import HookedModelClients
from khoailanggraph.modules.execution.infrastructure.sql_directive_sink import SqlDirectiveSink
from khoailanggraph.modules.execution.infrastructure.tool_calls import call_tool
from khoailanggraph.modules.execution.infrastructure.uploaded_hits import uploaded_documents_as_hits
from khoailanggraph.modules.threads.infrastructure.history import history_line, latest_messages
from khoailanggraph.modules.workflow import RunContext
from khoailanggraph.shared.random_ids import UUID
from khoailanggraph.shared.types.aggregate_ids import ProjectId
from khoailanggraph.shared.types.run_event_type import RunEventType

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from sqlalchemy import Engine

    from khoailanggraph.modules.execution.infrastructure.job_dependencies import RunJobDependencies
    from khoailanggraph.modules.execution.infrastructure.run_walk import RunWalk
    from khoailanggraph.modules.execution.infrastructure.step_execution import StepExecution


@dataclass(frozen=True)
class RunContextFactory:
    """Builds the context of one walk of a run."""

    engine: Engine
    dependencies: RunJobDependencies
    walk: RunWalk
    steps: StepExecution

    def create(self) -> RunContext:
        """The context that every node of the walk is handed."""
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
