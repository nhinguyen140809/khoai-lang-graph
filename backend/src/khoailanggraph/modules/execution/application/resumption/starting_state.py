"""Where a walk of a run begins: from the entry rule of the workflow for a start, from a copy of
the state kept before a step of another run for a retry, and else where the last walk of the run
stopped in the thread of the run: with the decision of the user when a step waited for it, or as
the thread stopped when its process stopped."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.resumption.run_recovery import (
    StoppedRunDependencies,
    undo_step_in_progress,
)
from khoailanggraph.modules.execution.application.walk.project_refs import project_refs
from khoailanggraph.modules.execution.application.walk.workflow_walker import WalkStart
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery, MessageId, NewMessage
from khoailanggraph.modules.workflow import (
    NodeId,
    REState,
    make_initial_state,
)
from khoailanggraph.shared.kernel.aggregate_ids import RunId
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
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
        """Where the walk begins. A run whose thread kept no state begins it: a retry with a copy
        of the state before the step it retries, any other run from the entry rule. A run that has a
        thread goes on in it; the steps that a stopped process left running are undone and run
        again, but the step that waited for the user, which goes on with the answer."""
        run = self.walk.run
        kept = self.checkpoints.latest(run.id)
        if kept is None:
            retried_from = self.walk.run_store.retried_step_of(run)
            if retried_from is not None:
                return WalkStart(state=self._forked_state(retried_from))
            return WalkStart.of_new_thread(self._started_state())
        asked = self._asked_step(resume_interrupt)
        for step in self.walk.step_store.running_steps_of_run(run.id):
            if asked is None or step.id != asked.id:
                self._undo_lost(step)
        state = workflow.checked_state(kept.state)
        if asked is None or resume_interrupt is None:
            return WalkStart(state=state)
        # The step that asked runs again with the answer: an intent router reads its messages again.
        self._give_to_router(self._messages_read_by(asked))
        if not asked.is_waiting:
            # The step went on with the answer before the process stopped: it runs again with it.
            return WalkStart(state=state, resumed_step=asked)
        decision = self.walk.interrupts.user_decision_of(resume_interrupt)
        if decision is None:
            msg = "the run has no decided interrupt to continue from"
            raise ValueError(msg)
        if decision.option == workflow.OTHER_OPTION:
            # Something else: the words of the user are a message of the thread, which goes to the
            # intent router, and the router writes the directive for the step that does the work.
            self._say_something_else(decision.feedback or "")
        return WalkStart(state=state, decision_id=str(decision.id), resumed_step=asked)

    def _undo_lost(self, step: RunStep) -> None:
        """Undo a step that a stopped process left running, so that its node runs again, and an
        intent router with the messages that the lost step read. They are read before the undo,
        which takes their delivery back."""
        read = self._messages_read_by(step)
        undo_step_in_progress(self._stopped_run_dependencies(), self.walk.run, step)
        self._give_to_router(read)

    def _messages_read_by(self, step: RunStep) -> list[ThreadMessage]:
        """The messages that an intent router step read: those delivered to it, or else those that
        started the run; none for a step of another node."""
        if step.node != INTENT_ROUTER:
            return []
        reads = self.walk.thread_messages.reads
        # The messages that start a run are read by its first step without being delivered.
        return reads.user_messages_of_step(step.id) or reads.user_messages_of_run(step.run_id)

    def _give_to_router(self, read: list[ThreadMessage]) -> None:
        """The intent router of the walk reads `read`, when there is any."""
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
        return state

    def _say_something_else(self, text: str) -> None:
        """The answer of the user that no option says, as their message in the thread: it waits for
        the intent router, which reads it at the start of the walk."""
        self.walk.thread_messages.writes.post(
            self.walk.thread_id,
            NewMessage(author=MessageAuthor.USER, content=text, delivery=MessageDelivery.PENDING),
        )

    def _forked_state(self, from_step_id: UUID) -> REState:
        """The state that a step of another run began from, copied into the thread of this run
        to walk from that step again, after the documents are brought back to that point."""
        original = self.walk.step_store.by_id(from_step_id)
        if original is None or original.step_seq is None:
            msg = "the step to retry from does not exist or was walked before states were kept"
            raise ValueError(msg)
        before = self.checkpoints.before_step(
            RunId(original.run_id), original.step_seq, NodeId(original.node)
        )
        if before is None:
            msg = "the run of the step to retry from kept no state before it"
            raise ValueError(msg)
        forked = self.checkpoints.fork(
            before,
            self.walk.run.id,
            {
                "status": RunStatus.RUNNING,
                "error": None,
                "run_config": dict(self.walk.config),
                # The safe point of the new run reads the messages that wait for it.
                "waiting_messages": [],
            },
        )
        if original.node == INTENT_ROUTER:
            # The step read the messages that were handed to it; its retry reads them again.
            self.walk.give_to_router(
                self.walk.thread_messages.reads.user_messages_of_step(original.id)
            )
        self.rewind.bring_back_before(original, self.walk.project.id, self.walk.run.started_by)
        return workflow.checked_state(forked.state)
