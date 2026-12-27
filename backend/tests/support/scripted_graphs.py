"""The graphs of the walks of an app without a graph library: every run walks the same scripted
steps, as the adapter of a real graph walks its nodes, and the states it keeps stay in memory."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.execution.application.walk.checkpoints import WalkGraphs
from khoailanggraph.modules.execution.application.walk.step_boundary import StepBoundary
from khoailanggraph.modules.execution.application.walk.workflow_walker import (
    NodeStarting,
    StateKept,
    UserAsked,
    WorkflowWalker,
)
from khoailanggraph.modules.workflow import checked_state, read_state_update, state_after
from khoailanggraph.shared.kernel.step_wait import StepWaitsForUser
from support.walk_doubles import InMemoryCheckpointStore, WalkCall

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping, Sequence

    from khoailanggraph.modules.execution.application.walk.workflow_walker import WalkEvent
    from khoailanggraph.modules.workflow import DecisionRequest, REState, RunContext
    from khoailanggraph.shared.kernel.aggregate_ids import RunId
    from khoailanggraph.shared.kernel.node_id import NodeId


@dataclass(frozen=True)
class ScriptedStep:
    """One step of the script: its node, what it asks the user before it returns, if anything,
    and the update of the state that it returns."""

    node: NodeId
    update: Mapping[str, object] = field(default_factory=dict)
    asks: DecisionRequest | None = None


class _StopsForUser(Exception):  # noqa: N818 - the signal that stops the walk, as an interrupt does
    """What the scripted graph stops on while a step waits for the user."""


@dataclass
class FakeScriptedWalkGraphs(WalkGraphs, WorkflowWalker):
    """Walks every run through `steps` in order. A walk goes on from the step after the last kept
    state, so the step that waited for the user runs again with the answer, and a run that is
    walked again after a stop does not repeat the steps that it kept."""

    steps: Sequence[ScriptedStep]
    checkpoints: InMemoryCheckpointStore = field(default_factory=InMemoryCheckpointStore)
    calls: list[WalkCall] = field(default_factory=list)
    # The decision that the step which waited goes on with, until it takes it.
    _decision_id: str | None = None

    def wait_for_user(self, asked: str) -> str:
        """See the port: the decision of a resumed walk, else the walk stops."""
        decision_id, self._decision_id = self._decision_id, None
        if decision_id is None:
            raise StepWaitsForUser(_StopsForUser(asked))
        return decision_id

    def walker_of(self, workflow_name: str, version: int, max_steps: int) -> WorkflowWalker:
        """See the port: the same script for every workflow."""
        return self

    def checkpoints_of(self, workflow_name: str, version: int) -> InMemoryCheckpointStore:
        """See the port: the same states for every workflow."""
        return self.checkpoints

    def start(self, run_id: RunId, initial: REState, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        self.calls.append(WalkCall("start", run_id, initial=initial))
        self.checkpoints.keep(run_id, initial, *self._next_node(0))
        return self._walk(run_id, context)

    def resume(self, run_id: RunId, decision_id: str, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        self.calls.append(WalkCall("resume", run_id, decision_id=decision_id))
        self._decision_id = decision_id
        return self._walk(run_id, context)

    def continue_after_stop(self, run_id: RunId, context: RunContext) -> Iterator[WalkEvent]:
        """See the port."""
        self.calls.append(WalkCall("continue_after_stop", run_id))
        return self._walk(run_id, context)

    def _walk(self, run_id: RunId, context: RunContext) -> Iterator[WalkEvent]:
        """Each step after the last kept state, as the adapter of a graph runs a node."""
        kept = self.checkpoints.latest(run_id)
        if kept is None:
            return
        state = checked_state(kept.state)
        boundary = context.elements.get(StepBoundary)
        assert isinstance(boundary, StepBoundary)
        for at in range(state.get("step_seq", 0), len(self.steps)):
            step = self.steps[at]
            yield NodeStarting(step.node)
            update = boundary.saved_update()
            if update is None:
                try:
                    if step.asks is not None:
                        assert context.user_decisions is not None
                        context.user_decisions.decision_on(step.asks)
                except StepWaitsForUser:
                    yield UserAsked()
                    return
                update = {**step.update, "step_seq": at + 1}
                boundary.record(state, read_state_update(update))
            state = checked_state(
                state_after(state, read_state_update({**update, "step_seq": at + 1}))
            )
            self.checkpoints.keep(run_id, state, *self._next_node(at + 1))
            yield StateKept(state)

    def _next_node(self, at: int) -> tuple[str, ...]:
        return (self.steps[at].node,) if at < len(self.steps) else ()


__all__ = ["FakeScriptedWalkGraphs", "ScriptedStep"]
