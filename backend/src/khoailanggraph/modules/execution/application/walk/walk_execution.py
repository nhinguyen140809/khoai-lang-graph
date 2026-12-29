"""The walk of a run over the graph of its workflow: the guards before each step, the steps as the
graph reaches them, and the end of the run once the walk stops, pauses or fails.

Before each step the guards check the run for a cancel and the step limit. A message that the user
sent meanwhile turns the walk to the intent router at the safe point after the node that ran.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.step_guards import (
    CancelGuard,
    StepGuard,
    StepLimitGuard,
    Verdict,
    verdict_of,
)
from khoailanggraph.modules.execution.application.walk.workflow_walker import (
    NodeStarting,
    StateKept,
    UserAsked,
)
from khoailanggraph.modules.runs import UnfinishedRunExistsError
from khoailanggraph.modules.threads import ThreadStage
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.types.errors import ErrorCode, NotNumberedError, run_code_of

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator

    from khoailanggraph.modules.execution.application.walk.checkpoints import CheckpointStore
    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.modules.execution.application.walk.step_execution import StepExecution
    from khoailanggraph.modules.execution.application.walk.workflow_walker import (
        WalkEvent,
        WalkStart,
        WorkflowWalker,
    )
    from khoailanggraph.modules.workflow import NodeId, REState, RunContext

# The point between two nodes, which is no step of the run.
SAFE_POINT = workflow.node_ids.SAFE_POINT


@dataclass
class WalkExecution:
    """The walk of one run in progress, and how the run ends when it stops."""

    walk: RunWalk
    steps: StepExecution
    # Walks the graph of the workflow and version of the run.
    walker: WorkflowWalker
    # The states that the graph keeps in the thread of the run.
    checkpoints: CheckpointStore
    # Starts the run that the pending messages started, in the transaction that ends this one;
    # without it the caller walks that run next.
    start_next: Callable[[RunId], None] | None = None

    def walk_from(self, start: WalkStart, context: RunContext) -> None:
        """Walk the graph of the run from `start` until it ends, stops, or waits for the user."""
        run_id = self.walk.run.id
        guards = self._guards()
        self.walk.state = start.state
        self.steps.resumed_step = start.resumed_step
        if start.begins_thread:
            self.checkpoints.forget(run_id)
        for event in walk_events(self.walker, start, run_id, context):
            match event:
                case NodeStarting(node=node):
                    if self._node_starting(guards, node) is not Verdict.PROCEED:
                        return
                case StateKept(state=state):
                    if self._state_reached(state):
                        return
                case UserAsked():
                    self.steps.wait()
                    return

    def _guards(self) -> list[StepGuard]:
        return [
            CancelGuard(self.walk.cancelled),
            StepLimitGuard(
                lambda: self.walk.run.step_count, self.walk.limits.max_steps, self.walk.fail
            ),
        ]

    def _node_starting(self, guards: list[StepGuard], node: NodeId) -> Verdict:
        """A node is about to run: the guards before it, then its step. The step that waited for
        the user goes on with the answer first: a message sent meanwhile comes after it. The safe
        point is no step."""
        if node == SAFE_POINT:
            return Verdict.PROCEED
        resumed = self.steps.resumed_step
        verdict = (
            Verdict.PROCEED
            if resumed is not None and resumed.node == node
            else verdict_of(guards, node)
        )
        if verdict is Verdict.PROCEED:
            self.steps.begin(node)
        return verdict

    def _state_reached(self, state: REState) -> bool:
        """The graph kept a state: the step that led there ended, and names it. True stops the
        walk."""
        self.walk.state = state
        self._note_checkpoint(state)
        if self.steps.replayed is not None:
            return self.steps.end_replay()
        return self.steps.take_stop()

    def _note_checkpoint(self, state: REState) -> None:
        """The step that ended with `state` names the state that the graph kept."""
        ended_seq = state.get("step_seq", 0) - 1
        if ended_seq < 0:
            return
        kept = self.checkpoints.latest(self.walk.run.id)
        if kept is not None and kept.state.get("step_seq") == state.get("step_seq"):
            self.walk.step_store.note_checkpoint(self.walk.run.id, ended_seq, kept.checkpoint_id)

    def fail_unexpected(self, exc: Exception) -> None:
        """The walk stopped on an error that no node caught: the run fails with it."""
        # The transaction rolled back: the run is read again as it was committed last.
        committed = self.walk.run_store.current(self.walk.run.id)
        if committed is not None:
            self.walk.run = committed
        if self.steps.step is not None:
            step = self.walk.step_store.by_id(self.steps.step.id)
            if step is not None and step.is_running:
                step.fail(self.walk.clock(), str(exc), step.produced)
                self.walk.step_store.save(step)
        self.walk.fail(run_code_of(exc), f"run executor: {exc}")

    def finish(self) -> RunId | None:
        """Close the walk: a pause, a cancel, a failure or a success; the run the pending messages
        of the thread start when this one succeeded."""
        self.walk.thread_messages.writes.lock_thread(self.walk.thread_id)
        run = self.walk.reload_run()
        if run is None:
            return None
        if run.status == RunStatus.CANCELLED:
            self._end_thread()
            self.walk.transaction.commit()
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
            self.walk.fail(
                ErrorCode.NODE_FAILED if error is None else error["code"],
                (error and error["message"]) or "the workflow failed",
            )
        journal = self.walk.journal
        journal.step = None
        if failed and self.walk.failure is not None:
            code, message = self.walk.failure
            run.fail(self.walk.clock(), code, message)
            journal.emit(
                RunEventType.ERROR,
                {"message": message, "code": code, "stage": run.current_stage},
            )
        else:
            run.reach(workflow.stage_names.DONE, run.iteration_count)
            run.succeed(self.walk.clock())
        journal.emit(RunEventType.DONE, {"status": run.status})
        self._end_thread()
        # The run ends before the next one starts: a thread has one unfinished run of a workflow.
        self.walk.run_store.save(run)
        follow_up = self._start_follow_up() if run.status == RunStatus.SUCCEEDED else None
        if follow_up is not None and self.start_next is not None:
            self.start_next(follow_up)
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
            self.walk.run, RunId(self.walk.new_id()), workflow.stage_names.INTENT_ROUTING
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


def walk_events(
    walker: WorkflowWalker, start: WalkStart, run_id: RunId, context: RunContext
) -> Iterator[WalkEvent]:
    """The events of the walk that `start` asks for: a new thread, the decision that the waiting
    step goes on with, or the thread as it stopped."""
    if start.begins_thread:
        return walker.start(run_id, start.state, context)
    if start.decision_id is not None:
        return walker.resume(run_id, start.decision_id, context)
    return walker.continue_after_stop(run_id, context)
