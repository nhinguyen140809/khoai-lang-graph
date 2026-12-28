"""What the nodes of a walk are handed: the context of the run, with its models behind the call
guards, and the elements that the factories give for the walk, whose tools are events of the run
and have a time limit.

`RunCallHooks` runs the call guards (the time of the step, the cost of the run, the budget of the
month) before a model call, then adds usage.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.application.model_calls.call_guards import (
    MonthBudgetGuard,
    RunCostGuard,
    StepTimeGuard,
)
from khoailanggraph.modules.execution.application.model_calls.call_hooks import RunCallHooks
from khoailanggraph.modules.execution.application.model_calls.model_clients import (
    HookedModelClients,
)
from khoailanggraph.modules.execution.application.walk.step_boundary import StepBoundary
from khoailanggraph.modules.execution.application.walk.step_calls import StepCallStore
from khoailanggraph.modules.execution.application.walk.step_decisions import StepDecisions
from khoailanggraph.modules.execution.infrastructure.run_context.run_elements import RunScope
from khoailanggraph.modules.execution.infrastructure.run_context.tool_calls import call_tool
from khoailanggraph.modules.runs.adapters import (
    run_decision_ledger,
    run_directive_sink,
    run_memory_summaries,
    run_step_recaps,
)
from khoailanggraph.modules.workflow import RunContext, WorkflowVersion
from khoailanggraph.shared.kernel.run_event_type import RunEventType

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping
    from datetime import timedelta

    from sqlalchemy import Engine
    from sqlalchemy.orm import Session

    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.modules.execution.application.walk.step_execution import StepExecution
    from khoailanggraph.modules.execution.infrastructure.run_context.job_dependencies import (
        RunJobDependencies,
    )


@dataclass(frozen=True)
class RunContextFactory:
    """Builds the context of one walk of a run: its own parts, and the elements that the factories
    of the composition root give."""

    engine: Engine
    dependencies: RunJobDependencies
    walk: RunWalk
    steps: StepExecution
    # The session of the walk, which the directives of its steps are written in.
    session: Session

    def create(self) -> RunContext:
        """The context that every node of the walk is handed."""
        dependencies = self.dependencies
        scope = WalkRunScope(self.engine, self.walk, self.steps, dependencies.runs.tool_timeout)
        return RunContext(
            run_id=str(self.walk.run.id),
            open_changes=self.walk.open_changes,
            keep_result=self.walk.results.append,
            note_stream=self.walk.journal.add_notes,
            kept_calls=StepCallStore(dependencies.call_results, self.steps),
            directive_sink=run_directive_sink(
                self.session,
                lambda: self.steps.step.id if self.steps.step is not None else None,
            ),
            step_recaps=run_step_recaps(self.session),
            decision_ledger=run_decision_ledger(self.session),
            user_decisions=StepDecisions(self.steps, dependencies.graphs.wait_for_user),
            waiting_message_ids=lambda: [
                str(message.id) for message in self.walk.pending_messages()
            ],
            memory_summaries=run_memory_summaries(self.session),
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
        ).with_elements(
            WorkflowVersion(self.walk.run.workflow_version),
            StepBoundary(self.steps.saved_update_of_step, self.steps.record),
            *(factory.element_for(scope) for factory in dependencies.element_factories),
        )


@dataclass(frozen=True)
class WalkRunScope(RunScope):
    """One walk of a run as the factories of the elements read it."""

    engine: Engine
    walk: RunWalk
    steps: StepExecution
    # How long one call of a tool may take.
    tool_timeout: timedelta

    def tool[**P, R](
        self, name: str, call: Callable[P, R], describe: Callable[P, Mapping[str, object]]
    ) -> Callable[P, R]:
        """A tool of the run: each call is an event, and it may take only so long."""

        def run(*args: P.args, **kwargs: P.kwargs) -> R:
            described = describe(*args, **kwargs)
            step = self.steps.step
            if step is not None:
                with self.walk.session_lock:
                    self.walk.journal.tell(
                        RunEventType.TOOL_CALL,
                        {
                            "node": step.node,
                            "step_id": str(step.id),
                            "tool": name,
                            "args": described,
                        },
                    )
                    self.walk.commit()
            return call_tool(name, described, self.tool_timeout, partial(call, *args, **kwargs))

        return run
