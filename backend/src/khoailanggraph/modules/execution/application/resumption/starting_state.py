"""Where a walk of a run begins: from the entry rule of the workflow for a start, from the decision
of the user for a resume, from the state kept before a step of another run for a retry, or where
the last walk stopped when its process stopped.

The graph keeps the state of a run in the thread of the run. A run that waited at a review before
the graph kept states has none: it resumes once from the state saved with its steps, in a new
thread."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.resumption.run_recovery import (
    StoppedRunDependencies,
    undo_lost_step,
    undo_step_in_progress,
)
from khoailanggraph.modules.execution.application.walk.graph_walker import WalkStart
from khoailanggraph.modules.execution.application.walk.project_refs import project_refs
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery, MessageId, NewMessage
from khoailanggraph.modules.workflow import (
    CheckpointPurpose,
    DirectiveKind,
    DirectiveSource,
    NodeId,
    REState,
    ReviewBrief,
    StageName,
    make_initial_state,
    update_between,
)
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, RunId
from khoailanggraph.shared.kernel.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping
    from uuid import UUID

    from khoailanggraph.modules.execution.application.walk.checkpoints import (
        Checkpoint,
        CheckpointStore,
    )
    from khoailanggraph.modules.execution.application.walk.ports import ChangeSetStore, RunRewind
    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.modules.runs import Interrupt, Run, RunDirectiveSink, RunStep, RunStepStore
    from khoailanggraph.modules.threads import ThreadMessage

INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER


@dataclass
class StartingState:
    """Builds the state that one walk of a run begins with."""

    walk: RunWalk
    # The undo of the steps that a stopped process lost, and the rewind of a retry.
    rewind: RunRewind
    # Where the changes of a decision of the user are saved.
    change_store: ChangeSetStore
    # Where the directive of a rework that the user asked for is written.
    directives: RunDirectiveSink
    # The states that the walks of the runs kept.
    checkpoints: CheckpointStore

    def build(self, resume_interrupt: UUID | None) -> WalkStart:
        """Where the walk begins; a state that a walk begins with names its first node in
        `start_at`."""
        answered = self.walk.interrupts.by_id(resume_interrupt) if resume_interrupt else None
        review_step = (
            None
            if answered is None or answered.step_id is None
            else self.walk.step_store.by_id(answered.step_id)
        )
        kept = self.checkpoints.latest(self.walk.run.id)
        if kept is not None and (going_on := self._going_on(kept, review_step)) is not None:
            return going_on
        reviewed = self._reviewed_checkpoint(review_step)
        if resume_interrupt is not None and reviewed is not None:
            undo_lost_step(
                self._stopped_run_dependencies(),
                self.walk.run,
                None if answered is None else answered.step_id,
            )
            base = workflow.checked_state(reviewed.state)
            resumed = self._resumed_state(resume_interrupt, base)
            return WalkStart(
                state=resumed,
                graph_input=update_between(base, resumed),
                from_checkpoint=reviewed.checkpoint_id,
            )
        return WalkStart.of_new_thread(self._state_without_checkpoint(resume_interrupt, answered))

    def _going_on(self, kept: Checkpoint, review_step: RunStep | None) -> WalkStart | None:
        """The walk goes on where the last one stopped, in this part of the run; None when this
        part begins again. A part starts with the run, or with the answer to the review that
        `review_step` asked.

        A step that ended was saved before the graph kept the state after it, so it is not done
        again; a step that the stopped process did not save is undone and begins again. The
        answer to a review is saved with the first step after it, and the state that holds it is
        kept before that step, so that part goes on once its first step began. A start or a
        retry gives its first step what it reads in memory, so that part begins again until one
        of its steps ended."""
        run = self.walk.run
        after = 0 if review_step is None else review_step.sequence
        part = [step for step in self.walk.step_store.steps_of_run(run.id) if step.sequence > after]
        began_again = all(step.is_running for step in part) if review_step is None else not part
        if began_again:
            return None
        for step in part:
            if step.is_running:
                undo_step_in_progress(self._stopped_run_dependencies(), run, step)
        return WalkStart(state=workflow.checked_state(kept.state), graph_input=None)

    def _reviewed_checkpoint(self, review_step: RunStep | None) -> Checkpoint | None:
        """The state that the step of the review ended with; None for a review asked before the
        graph kept states."""
        if review_step is None or review_step.step_seq is None:
            return None
        return self.checkpoints.after_step(self.walk.run.id, review_step.step_seq)

    def _state_without_checkpoint(
        self, resume_interrupt: UUID | None, answered: Interrupt | None
    ) -> REState:
        """The whole state that a walk of a new thread begins with."""
        retried_from = self.walk.run_store.retried_step_of(self.walk.run)
        lost_step = undo_lost_step(
            self._stopped_run_dependencies(),
            self.walk.run,
            None if answered is None else answered.step_id,
        )
        saved = (
            _last_saved_state(self.walk.step_store, self.walk.run)
            if lost_step is not None
            else None
        )
        if lost_step is not None and saved is not None:
            return self._state_to_walk_on(saved, NodeId(lost_step.node))
        if resume_interrupt is not None:
            return self._resumed_state(resume_interrupt)
        if retried_from is not None:
            return self._retried_state(retried_from)
        return self._started_state()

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

    def _resumed_state(  # noqa: C901, PLR0915, PLR0914 - older than the rule
        self, interrupt_id: UUID, reviewed: REState | None = None
    ) -> REState:
        """The state after a checkpoint with the decision of the user in it, ready to walk on.
        `reviewed` is the state that the review ended with; without it, the state saved with the
        step of the review."""
        interrupt = self.walk.interrupts.by_id(interrupt_id)
        decision = self.walk.interrupts.user_decision_of(interrupt_id)
        if interrupt is None or decision is None or interrupt.step_id is None:
            msg = "the run has no decided interrupt to continue from"
            raise ValueError(msg)
        saved = (
            reviewed if reviewed is not None else self.walk.step_store.state_of(interrupt.step_id)
        )
        if saved is None:
            msg = "the step of the interrupt saved no state"
            raise ValueError(msg)
        state = workflow.checked_state(dict(saved))
        option = str(decision.option or "")
        asked = workflow.asked_questions_of(interrupt.questions)
        given = workflow.question_answers_of(decision.answers)
        outcome = workflow.answered_outcome(
            NodeId(interrupt.node), option, decision.feedback, asked, given
        )
        state["checkpoint_outcomes"] = [*state["checkpoint_outcomes"], outcome]
        feedback = outcome["feedback"]
        if feedback:
            state["human_feedback"] = [*state["human_feedback"], feedback]
        prompts = {question["key"]: question["prompt"] for question in asked}
        clarifications = []
        for key, answer in given.items():
            text = answer["text"] or ", ".join(answer["choice_keys"])
            if not text and answer["number"] is not None:
                text = str(answer["number"])
            if text:
                clarifications.append(f"- {prompts.get(key, key)}: {text}")
        state["status"] = RunStatus.RUNNING
        state["interrupt_payload"] = None
        chosen: Mapping[str, object] = next(
            (entry for entry in interrupt.options if entry["key"] == option), {}
        )
        self.walk.journal.user_id = decision.decided_by
        if chosen.get("approves"):
            approval = self.walk.open_changes()
            for artifact_id in sorted(interrupt.reviewed_artifact_ids):
                approval.approve_artifact(ArtifactId(artifact_id))
            self.change_store.save(approval)
        version = self.walk.run.workflow_version
        target = workflow.next_node(NodeId(interrupt.node), state, version)
        settle_asked_idea(NodeId(interrupt.node), target, state, clarifications, version)
        if option == workflow.OTHER_OPTION:
            # Something else: the words of the user are a message of the thread, which goes to the
            # intent router, and the router writes the directive for the step that does the work.
            self._say_something_else(decision.feedback or "")
        elif option and not chosen.get("approves"):
            directive = self.directives.create_directive(
                str(self.walk.run.id),
                DirectiveKind.REWORK,
                target_node=target,
                source=DirectiveSource.REVIEW_FEEDBACK,
                iteration=int(state["iteration_count"]),
                instruction=feedback or str(chosen.get("label", option)),
                items=[],
                decision_id=decision.id,
            )
            state["rework_directives"] = [*state["rework_directives"], directive]
        state["start_at"] = target
        self.walk.run.reach(StageName(state["current_stage"]), self.walk.run.iteration_count)
        # A walk that begins again after this step, or a retry from the next one, finds the answer.
        self.walk.step_store.keep_state(interrupt.step_id, state)
        return state

    def _state_to_walk_on(self, saved: Mapping[str, object], node: NodeId) -> REState:
        """A stored state, ready to begin at a node."""
        state = workflow.checked_state(saved)
        state["status"] = RunStatus.RUNNING
        state["error"] = None
        state["interrupt_payload"] = None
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


def settle_asked_idea(
    node: NodeId,
    target: NodeId,
    state: REState,
    clarifications: list[str],
    workflow_version: int,
) -> None:
    """What the user answered to questions that no review follows.

    Questions asked about the idea before the research begin become part of the idea that the
    research and the interviews read. Questions asked about a message go back to the router with
    the message, so that it reads the message together with the answers, even when the user left
    them blank."""
    spec = workflow.definition_of_run(workflow_version).graph.nodes().get(node)
    if workflow.checkpoint_purpose(spec) is not CheckpointPurpose.ASK or (
        spec is not None and spec.get("asks_before") is not None
    ):
        return
    text = "\n\nClarifications from the user:\n" + "\n".join(clarifications)
    if target == INTENT_ROUTER:
        briefs = dict(state.get("review_briefs", {}))
        asked = briefs.get(node, ReviewBrief())
        answers = text if clarifications else "\n\n(The user left the questions unanswered.)"
        briefs[node] = {**asked, "answered_message": asked.get("message", "") + answers}
        state["review_briefs"] = briefs
    elif clarifications:
        state["initial_intent"] = str(state.get("initial_intent", "")) + text


def _last_saved_state(steps: RunStepStore, run: Run) -> dict[str, object] | None:
    """The workflow state after the last step of the run that saved one."""
    step = steps.last_step_with_state(run.id)
    return None if step is None else steps.state_of(step.id)
