"""The state that a walk of a run begins with: from the entry rule of the workflow for a start, from
the decision of the user for a resume, from the state saved before a step of another run for a
retry, or from the last saved state when a stopped walker lost a step."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import TypeAdapter

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.project_refs import project_refs
from khoailanggraph.modules.execution.application.run_recovery import (
    StoppedRunStores,
    undo_lost_step,
)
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
)
from khoailanggraph.shared.types.aggregate_ids import ArtifactId, RunId
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.execution.application.ports import ChangeSetStore, RunRewind
    from khoailanggraph.modules.execution.application.run_walk import RunWalk
    from khoailanggraph.modules.runs import Run, RunDirectiveSink, RunStep, RunStepStore
    from khoailanggraph.modules.threads import ThreadMessage
    from khoailanggraph.shared.random_ids import UUID

INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER
# The questions of a review and the answers of the user, as their rows keep them.
_ASKED = TypeAdapter(list[workflow.AskedQuestion])
_ANSWERS = TypeAdapter(dict[str, workflow.QuestionAnswer])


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

    def build(self, resume_interrupt: UUID | None) -> REState:
        """The state the walk begins with; its `start_at` names the node to begin at."""
        retried_from = self.walk.run_store.retried_step_of(self.walk.run)
        answered = self.walk.interrupts.by_id(resume_interrupt) if resume_interrupt else None
        lost_step = undo_lost_step(
            self._stopped_run_stores(),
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

    def _stopped_run_stores(self) -> StoppedRunStores:
        walk = self.walk
        return StoppedRunStores(
            runs=walk.run_store,
            steps=walk.step_store,
            events=walk.events,
            thread_messages=walk.thread_messages,
            costs=walk.costs,
            rewind=self.rewind,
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
            refs = project_refs(self.walk.changes.entries, self.walk.project.id)
            state = workflow.checked_state({**state, **refs})
            state["current_stage"] = self.walk.run.current_stage
            state["start_at"] = INTENT_ROUTER
        return state

    def _resumed_state(self, interrupt_id: UUID) -> REState:  # noqa: C901, PLR0915, PLR0914 - older than the rule
        """The state after a checkpoint with the decision of the user in it, ready to walk on."""
        interrupt = self.walk.interrupts.by_id(interrupt_id)
        decision = self.walk.interrupts.user_decision_of(interrupt_id)
        if interrupt is None or decision is None or interrupt.step_id is None:
            msg = "the run has no decided interrupt to continue from"
            raise ValueError(msg)
        saved = self.walk.step_store.state_of(interrupt.step_id)
        if saved is None:
            msg = "the step of the interrupt saved no state"
            raise ValueError(msg)
        state = workflow.checked_state(saved)
        option = str(decision.option or "")
        asked = _ASKED.validate_python([dict(question) for question in interrupt.questions])
        given = _ANSWERS.validate_python(
            {key: dict(answer) for key, answer in decision.answers.items()}
        )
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
            for artifact_id in sorted(interrupt.reviewed_artifact_ids):
                self.walk.changes.approve_artifact(ArtifactId(artifact_id))
            self.change_store.save(self.walk.changes)
        target = workflow.next_after_checkpoint(NodeId(interrupt.node), state)
        settle_asked_idea(NodeId(interrupt.node), target, state, clarifications)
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

    def _retried_state(self, from_step_id: UUID) -> REState:
        """The state saved before a step of another run, to walk from that step again."""
        original = self.walk.step_store.by_id(from_step_id)
        if original is None:
            msg = "the step to retry from does not exist"
            raise ValueError(msg)
        previous = self._step_before(original)
        saved = None if previous is None else self.walk.step_store.state_of(previous.id)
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
    node: NodeId, target: NodeId, state: REState, clarifications: list[str]
) -> None:
    """What the user answered to questions that no review follows.

    Questions asked about the idea before the research begin become part of the idea that the
    research and the interviews read. Questions asked about a message go back to the router with
    the message, so that it reads the message together with the answers, even when the user left
    them blank."""
    spec = workflow.latest_definition().graph.nodes().get(node)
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
