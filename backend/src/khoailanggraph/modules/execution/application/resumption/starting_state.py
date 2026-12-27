"""Where a walk of a run begins: from the entry rule of the workflow for a start, from the state
kept before a step of another run for a retry, and else where the last walk of the run stopped in
the thread of the run: with the decision of the user when a step waited for it, or as the thread
stopped when its process stopped."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.resumption.run_recovery import (
    StoppedRunDependencies,
    undo_step_in_progress,
)
from khoailanggraph.modules.execution.application.walk.graph_walker import WalkStart
from khoailanggraph.modules.execution.application.walk.project_refs import project_refs
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery, MessageId, NewMessage
from khoailanggraph.modules.workflow import (
    NodeId,
    REState,
    make_initial_state,
)
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from khoailanggraph.modules.execution.application.walk.checkpoints import (
        CheckpointStore,
    )
    from khoailanggraph.modules.execution.application.walk.ports import RunRewind
    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.modules.runs import RunStep
    from khoailanggraph.modules.threads import ThreadMessage

INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER


@dataclass
class StartingState:
    """Builds the state that one walk of a run begins with."""

    walk: RunWalk
    # The undo of the steps that a stopped process lost, and the rewind of a retry.
    rewind: RunRewind
    # The states that the walks of the runs kept.
    checkpoints: CheckpointStore

    def build(self, resume_interrupt: UUID | None) -> WalkStart:
        """Where the walk begins. A run whose thread kept no state begins it: a retry from the
        state before the step it retries, any other run from the entry rule. A run that has a
        thread goes on in it; the steps that a stopped process left running are undone and run
        again, but the step that waited for the user, which goes on with the answer."""
        run = self.walk.run
        kept = self.checkpoints.latest(run.id)
        if kept is None:
            retried_from = self.walk.run_store.retried_step_of(run)
            if retried_from is not None:
                return WalkStart.of_new_thread(self._retried_state(retried_from))
            return WalkStart.of_new_thread(self._started_state())
        asked = self._asked_step(resume_interrupt)
        for step in self.walk.step_store.running_steps_of_run(run.id):
            if asked is None or step.id != asked.id:
                self._undo_lost(step)
        state = workflow.checked_state(kept.state)
        if asked is None or resume_interrupt is None:
            return WalkStart(state=state, graph_input=None)
        if not asked.is_waiting:
            # The step went on with the answer before the process stopped: it runs again with it.
            return WalkStart(state=state, graph_input=None, resumed_step=asked)
        decision = self.walk.interrupts.user_decision_of(resume_interrupt)
        if decision is None:
            msg = "the run has no decided interrupt to continue from"
            raise ValueError(msg)
        if decision.option == workflow.OTHER_OPTION:
            # Something else: the words of the user are a message of the thread, which goes to the
            # intent router, and the router writes the directive for the step that does the work.
            self._say_something_else(decision.feedback or "")
        return WalkStart(
            state=state,
            graph_input=None,
            decision_id=str(decision.id),
            resumed_step=asked,
        )

    def _undo_lost(self, step: RunStep) -> None:
        """Undo a step that a stopped process left running, so that its node runs again. The
        intent router reads again the messages that the lost step read: those delivered to it, or
        else those that started the run."""
        reads = self.walk.thread_messages.reads
        read = []
        if step.node == INTENT_ROUTER:
            # The messages that start a run are read by its first step without being delivered.
            read = reads.user_messages_of_step(step.id) or reads.user_messages_of_run(step.run_id)
        undo_step_in_progress(self._stopped_run_dependencies(), self.walk.run, step)
        if read:
            self.walk.give_to_router(read)

    def _asked_step(self, resume_interrupt: UUID | None) -> RunStep | None:
        """The step that asked what the user answered; None for a walk that no answer starts."""
        answered = self.walk.interrupts.by_id(resume_interrupt) if resume_interrupt else None
        if answered is None or answered.step_id is None:
            return None
        return self.walk.step_store.by_id(answered.step_id)

    def _stopped_run_dependencies(self) -> StoppedRunDependencies:
        walk = self.walk
        return StoppedRunDependencies(
            runs=walk.run_store,
            interrupts=walk.interrupts,
            steps=walk.step_store,
            events=walk.events,
            thread_messages=walk.thread_messages,
            costs=walk.costs,
            rewind=self.rewind,
            clock=walk.clock,
        )

    def _first_message(self, starting: ThreadMessage | None) -> ThreadMessage | None:
        """The message that the project started from, else the message that started the run."""
        initial = self.walk.project.initial_message_id
        if initial is None:
            return starting
        return self.walk.thread_messages.reads.message(MessageId(initial))

    def _started_state(self) -> REState:
        sent = self.walk.thread_messages.reads.user_messages_of_run(self.walk.run.id)
        starting = sent[0] if sent else None
        first_message = self._first_message(starting)
        intent = first_message.content if first_message is not None else ""
        first_run = starting is not None and self.walk.project.initial_message_id == starting.id
        state = make_initial_state(
            str(self.walk.project.id), intent, self.walk.config, first_run=first_run
        )
        # Every run begins at the intent router, which reads the messages the run starts with: the
        # first message is the idea itself, and later ones say what to do next.
        self.walk.give_to_router(sent)
        if not first_run:
            refs = project_refs(self.walk.open_changes().entries, self.walk.project.id)
            state = workflow.checked_state({**state, **refs})
            state["current_stage"] = self.walk.run.current_stage
            state["start_at"] = INTENT_ROUTER
        return state

    def _state_to_walk_on(self, saved: Mapping[str, object], node: NodeId) -> REState:
        """A stored state, ready to begin at a node."""
        state = workflow.checked_state(saved)
        state["status"] = RunStatus.RUNNING
        state["error"] = None
        state["run_config"] = dict(self.walk.config)
        state["start_at"] = node
        return state

    def _say_something_else(self, text: str) -> None:
        """The answer of the user that no option says, as their message in the thread: it waits for
        the intent router, which reads it at the start of the walk."""
        self.walk.thread_messages.writes.post(
            self.walk.thread_id,
            NewMessage(author=MessageAuthor.USER, content=text, delivery=MessageDelivery.PENDING),
        )

    def _step_before(self, step: RunStep) -> RunStep | None:
        """The step that saved the state a step began with, which may belong to an earlier run.

        A run that retries starts its own steps at one, so the first of them began with the state
        saved by the step before the one that its run retried from, in the run it retried. A step
        that was lost saved none.
        """
        steps = self.walk.step_store
        previous = steps.last_step_with_state(step.run_id, before=step.sequence)
        if previous is not None:
            return previous
        run = self.walk.run_store.current(RunId(step.run_id))
        retried_from = self.walk.run_store.retried_step_of(run) if run is not None else None
        if retried_from is None:
            return None
        retried = steps.by_id(retried_from)
        return self._step_before(retried) if retried is not None else None

    def _state_before(self, step: RunStep) -> Mapping[str, object] | None:
        """The state that a step began from: the one its walk kept, else the one saved with the
        step before it, for a step walked before the graph kept states."""
        if step.step_seq is not None:
            kept = self.checkpoints.before_step(
                RunId(step.run_id), step.step_seq, NodeId(step.node)
            )
            if kept is not None:
                return kept.state
        previous = self._step_before(step)
        return None if previous is None else self.walk.step_store.state_of(previous.id)

    def _retried_state(self, from_step_id: UUID) -> REState:
        """The state saved before a step of another run, to walk from that step again."""
        original = self.walk.step_store.by_id(from_step_id)
        if original is None:
            msg = "the step to retry from does not exist"
            raise ValueError(msg)
        saved = self._state_before(original)
        if saved is None:
            sent = self.walk.thread_messages.reads.user_messages_of_run(original.run_id)
            starting = sent[0] if sent else None
            first = self._first_message(starting)
            state = make_initial_state(
                str(self.walk.project.id),
                first.content if first is not None else "",
                self.walk.config,
                first_run=starting is not None
                and self.walk.project.initial_message_id == starting.id,
            )
            if original.node == INTENT_ROUTER:
                self.walk.give_to_router(sent)
        else:
            state = self._state_to_walk_on(saved, NodeId(original.node))
            if original.node == INTENT_ROUTER:
                # The step read the messages that were handed to it; its retry reads them again.
                self.walk.give_to_router(
                    self.walk.thread_messages.reads.user_messages_of_step(original.id)
                )
        state["start_at"] = NodeId(original.node)
        self.rewind.bring_back_before(original, self.walk.project.id, self.walk.run.started_by)
        return state
