"""The state that a walk of a run begins with: from the entry rule of the workflow for a start, from
the decision of the user for a resume, from the state saved before a step of another run for a
retry, or from the last saved state when a stopped walker lost a step."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from pydantic import TypeAdapter
from sqlalchemy import select

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.infrastructure import recovery, restore
from khoailanggraph.modules.execution.infrastructure.change_sets import run_unit_of_work
from khoailanggraph.modules.execution.infrastructure.project_refs import project_refs
from khoailanggraph.modules.execution.infrastructure.run_json import run_json_bytes
from khoailanggraph.modules.execution.infrastructure.sql_directive_sink import SqlDirectiveSink
from khoailanggraph.modules.runs.infrastructure import config as run_config_rules
from khoailanggraph.modules.runs.infrastructure.tables import (
    HumanDecisionRow,
    InterruptRow,
    RunRow,
    RunStepRow,
)
from khoailanggraph.modules.threads import MessageAuthor, MessageDelivery
from khoailanggraph.modules.threads.infrastructure.sequence import add_message_sync
from khoailanggraph.modules.threads.infrastructure.tables import MessageRow
from khoailanggraph.modules.workflow import (
    CheckpointPurpose,
    DirectiveKind,
    DirectiveSource,
    NodeId,
    REState,
    ReviewBrief,
    make_initial_state,
)
from khoailanggraph.shared.database.json_bytes import read_list, read_object, read_objects
from khoailanggraph.shared.database.origin import Actor, Origin
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.aggregate_ids import parse_artifact_id
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy import ColumnElement

    from khoailanggraph.modules.execution.infrastructure.run_walk import RunWalk
    from khoailanggraph.shared.random_ids import UUID

INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER
# The questions of a review and the answers of the user, as their rows keep them.
_ASKED = TypeAdapter(list[workflow.AskedQuestion])
_ANSWERS = TypeAdapter(dict[str, workflow.QuestionAnswer])


@dataclass
class StartingState:
    """Builds the state that one walk of a run begins with."""

    walk: RunWalk

    def build(self, resume_interrupt: UUID | None) -> REState:
        """The state the walk begins with; its `start_at` names the node to begin at."""
        retried_from = run_config_rules.retry_from_step_of(self.walk.run.input_json)
        answered = (
            self.walk.session.get(InterruptRow, resume_interrupt) if resume_interrupt else None
        )
        lost_step = recovery.undo_lost_step(self.walk.session, self.walk.run, answered)
        saved = (
            recovery.last_saved_state(self.walk.session, self.walk.run)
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

    def _user_messages(self, *where: ColumnElement[bool]) -> list[MessageRow]:
        """The messages of the user that match `where`, in the order they were sent."""
        return list(
            self.walk.session.scalars(
                select(MessageRow)
                .where(MessageRow.author == MessageAuthor.USER, *where)
                .order_by(MessageRow.sequence)
            ).all()
        )

    def _started_state(self) -> REState:
        sent = self._user_messages(MessageRow.run_id == self.walk.run.id)
        starting = sent[0] if sent else None
        first_message = (
            self.walk.session.get(MessageRow, self.walk.project.initial_message_id)
            if self.walk.project.initial_message_id
            else starting
        )
        intent = first_message.content if first_message is not None else ""
        first_run = starting is not None and self.walk.project.initial_message_id == starting.id
        state = make_initial_state(
            str(self.walk.project.id), intent, self.walk.config, first_run=first_run
        )
        # Every run begins at the intent router, which reads the messages the run starts with: the
        # first message is the idea itself, and later ones say what to do next.
        self.walk.give_to_router(sent)
        if not first_run:
            refs = project_refs(self.walk.session, self.walk.changes.entries, self.walk.project.id)
            state = workflow.checked_state({**state, **refs})
            state["current_stage"] = self.walk.run.current_stage
            state["start_at"] = INTENT_ROUTER
        return state

    def _resumed_state(self, interrupt_id: UUID) -> REState:  # noqa: C901, PLR0915, PLR0914 - older than the rule
        """The state after a checkpoint with the decision of the user in it, ready to walk on."""
        interrupt = self.walk.session.get(InterruptRow, interrupt_id)
        decision = self.walk.session.scalar(
            select(HumanDecisionRow).where(HumanDecisionRow.interrupt_id == interrupt_id)
        )
        if interrupt is None or decision is None or interrupt.step_id is None:
            msg = "the run has no decided interrupt to continue from"
            raise ValueError(msg)
        step = self.walk.session.get(RunStepRow, interrupt.step_id)
        if step is None or step.state_json is None:
            msg = "the step of the interrupt saved no state"
            raise ValueError(msg)
        state = workflow.checked_state(read_object(step.state_json))
        option = str(decision.option or "")
        asked = _ASKED.validate_python(read_list(interrupt.questions_json))
        given = _ANSWERS.validate_python(read_object(decision.answers_json))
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
            (entry for entry in read_objects(interrupt.options_json) if entry["key"] == option), {}
        )
        self.walk.journal.user_id = decision.decided_by
        if chosen.get("approves"):
            for ref in read_objects(interrupt.artifacts_json):
                self.walk.changes.approve_artifact(parse_artifact_id(str(ref["artifact_id"])))
            run_unit_of_work(self.walk.session).save(self.walk.changes, self.walk.journal)
        target = workflow.next_after_checkpoint(NodeId(interrupt.node), state)
        settle_asked_idea(NodeId(interrupt.node), target, state, clarifications)
        if option == workflow.OTHER_OPTION:
            # Something else: the words of the user are a message of the thread, which goes to the
            # intent router, and the router writes the directive for the step that does the work.
            self._say_something_else(decision.feedback or "")
        elif option and not chosen.get("approves"):
            directive = SqlDirectiveSink(self.walk.session, lambda: None).create_directive(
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
        self.walk.run.current_stage = state["current_stage"]
        # A walk that begins again after this step, or a retry from the next one, finds the answer.
        step.state_json = run_json_bytes(state)
        return state

    def _state_to_walk_on(self, saved: bytes, node: NodeId) -> REState:
        """A stored state, ready to begin at a node."""
        state = workflow.checked_state(read_object(saved))
        state["status"] = RunStatus.RUNNING
        state["error"] = None
        state["interrupt_payload"] = None
        state["run_config"] = dict(self.walk.config)
        state["start_at"] = node
        return state

    def _say_something_else(self, text: str) -> None:
        """The answer of the user that no option says, as their message in the thread: it waits for
        the intent router, which reads it at the start of the walk."""
        add_message_sync(
            self.walk.session,
            self.walk.thread.id,
            lambda sequence: MessageRow(
                thread_id=self.walk.thread.id,
                sequence=sequence,
                author=MessageAuthor.USER,
                content=text,
                delivery=MessageDelivery.PENDING,
            ),
        )
        self.walk.thread.last_message_at = utcnow()
        self.walk.session.flush()

    def _step_before(self, step: RunStepRow) -> RunStepRow | None:
        """The step that saved the state a step began with, which may belong to an earlier run.

        A run that retries starts its own steps at one, so the first of them began with the state
        saved by the step before the one that its run retried from, in the run it retried.
        """
        previous = self.walk.session.scalar(
            select(RunStepRow)
            .where(
                RunStepRow.run_id == step.run_id,
                RunStepRow.sequence < step.sequence,
                # A step that was lost saved none.
                RunStepRow.state_json.is_not(None),
            )
            .order_by(RunStepRow.sequence.desc())
            .limit(1)
        )
        if previous is not None:
            return previous
        run = self.walk.session.get(RunRow, step.run_id)
        retried_from = run_config_rules.retry_from_step_of(run.input_json) if run else None
        if retried_from is None:
            return None
        retried = self.walk.session.get(RunStepRow, retried_from)
        return self._step_before(retried) if retried is not None else None

    def _retried_state(self, from_step_id: UUID) -> REState:
        """The state saved before a step of another run, to walk from that step again."""
        original = self.walk.session.get(RunStepRow, from_step_id)
        if original is None:
            msg = "the step to retry from does not exist"
            raise ValueError(msg)
        previous = self._step_before(original)
        if previous is None or previous.state_json is None:
            sent = self._user_messages(MessageRow.run_id == original.run_id)
            starting = sent[0] if sent else None
            first = (
                self.walk.session.get(MessageRow, self.walk.project.initial_message_id)
                if self.walk.project.initial_message_id
                else starting
            )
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
            state = self._state_to_walk_on(previous.state_json, NodeId(original.node))
            if original.node == INTENT_ROUTER:
                # The step read the messages that were handed to it; its retry reads them again.
                self.walk.give_to_router(
                    self._user_messages(MessageRow.delivered_in_step_id == original.id)
                )
        state["start_at"] = NodeId(original.node)
        restore.bring_back(
            self.walk.session,
            self.walk.project.id,
            original,
            Origin(actor=Actor.USER, user_id=self.walk.run.started_by, run_id=self.walk.run.id),
        )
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
