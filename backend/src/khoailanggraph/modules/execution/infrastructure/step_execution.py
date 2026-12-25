"""One step of a run: its row from the moment its node begins, the text, notes and usage while the
node calls models, and at its end the items it produced, the state after it and the interrupt of a
checkpoint."""

from __future__ import annotations

import time
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.infrastructure import step_results
from khoailanggraph.modules.execution.infrastructure.project_refs import heard_persona
from khoailanggraph.modules.execution.infrastructure.run_json import run_json_bytes
from khoailanggraph.modules.model_access import Usage, add_usage, zero_usage
from khoailanggraph.modules.runs import InterruptStatus
from khoailanggraph.modules.runs.infrastructure.tables import (
    HumanDecisionRow,
    InterruptRow,
    RunStepRow,
)
from khoailanggraph.modules.threads import MessageDelivery
from khoailanggraph.modules.workflow import NodeId, QuestionSource, StepStatus
from khoailanggraph.shared.random_ids import new_id
from khoailanggraph.shared.system_clock import utcnow
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.aggregate_ids import parse_item_id
from khoailanggraph.shared.types.errors import run_code_named
from khoailanggraph.shared.types.run_event_type import RunEventType
from khoailanggraph.shared.types.run_status import RunStatus

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.execution.infrastructure.run_walk import RunWalk
    from khoailanggraph.shared.types.model_id import ModelId

TOKEN_GROUP_SECONDS = 0.2
INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER
# The nodes whose step speaks with one persona, named as the subject of the step.
PERSONA_NODES = frozenset({workflow.node_ids.INTERVIEWER, workflow.node_ids.PERSONA_AGENT})

# What a node returned: the keys of the state that it changes.
type NodeReturn = workflow.REStateUpdate


@dataclass
class StepExecution:
    """The step in progress of one walk; between two steps it holds none."""

    walk: RunWalk
    step: RunStepRow | None = None
    # What the node of the step returned so far.
    returned: NodeReturn = field(default_factory=workflow.REStateUpdate)
    usage: Usage = field(default_factory=zero_usage)
    calls: int = 0
    model_id: ModelId | None = None
    started: float = 0.0
    text_buffer: list[str] = field(default_factory=list)
    text_flushed_at: float = 0.0

    def begin(self, node: NodeId) -> None:
        """The node is about to run: its step begins."""
        walk = self.walk
        run = walk.run
        spec = workflow.latest_definition().graph.nodes().get(node)
        node_stage = None if spec is None else spec.get("stage")
        state = walk.state
        subject = None
        if state is not None and node in PERSONA_NODES:
            subject = heard_persona(state, walk.changes.entries)
        step = RunStepRow(
            id=new_id(),
            run_id=run.id,
            sequence=run.step_count + 1,
            node=node,
            agent_role=None if spec is None else spec.get("agent_role"),
            stage=node_stage or run.current_stage,
            status=StepStatus.RUNNING,
            iteration=int(state["iteration_count"]) if state is not None else 0,
            subject_item_id=parse_item_id(str(subject["item_id"])) if subject else None,
            started_at=utcnow(),
        )
        walk.session.add(step)
        run.step_count = step.sequence
        run.current_stage = step.stage
        walk.session.flush()
        self.step = step
        walk.trace.begin_step(step)
        self.started = time.monotonic()
        self.text_buffer = []
        self.returned = {}
        self.usage = zero_usage()
        self.calls = 0
        self.model_id = None
        journal = walk.journal
        journal.begin_node(step.id, None if step.agent_role is None else AgentRole(step.agent_role))
        journal.tell(
            RunEventType.NODE_START,
            {
                "node": node,
                "step_id": str(step.id),
                "agent_role": step.agent_role,
                "stage": step.stage,
                "iteration": step.iteration,
                "persona_key": subject["key"] if subject else None,
            },
        )
        self._name_project(step)
        if node == INTENT_ROUTER:
            self._hand_messages_to_router(step)
        walk.commit()

    def _name_project(self, step: RunStepRow) -> None:
        """A project created without a name gets one from the intent of its first run."""
        walk = self.walk
        if walk.project.name is not None or walk.state is None:
            return
        name = walk.projects.name_from_idea(walk.project.id, str(walk.state["initial_intent"]))
        if name is None:
            return
        walk.project = replace(walk.project, name=name)
        walk.journal.tell(
            RunEventType.PROJECT_NAMED,
            {"step_id": str(step.id), "project_id": str(walk.project.id), "name": name},
        )

    def _hand_messages_to_router(self, step: RunStepRow) -> None:
        """The messages that wait are delivered to the intent router in this step."""
        waiting = self.walk.pending_messages()
        for message in waiting:
            message.delivery = MessageDelivery.DELIVERED
            message.delivered_in_step_id = step.id
            self.walk.journal.tell(
                RunEventType.MESSAGE_DELIVERED,
                {"message_id": str(message.id), "step_id": str(step.id), "node": INTENT_ROUTER},
            )
        if waiting:
            self.walk.give_to_router(waiting)

    def finish(self) -> bool:
        """The step ended: record it. Returns True when the walk must stop here."""
        walk = self.walk
        step = self.step
        state = walk.state
        if step is None or state is None:
            return False
        failed = self.returned.get("status") == RunStatus.FAILED
        step.status = StepStatus.FAILED if failed else StepStatus.SUCCEEDED
        step.finished_at = utcnow()
        self.store_usage()
        if not failed:
            step_results.save_results(walk.session, walk.results, walk.journal, walk.trace)
        step_results.forget_results(walk.results)
        step.produced_json = run_json_bytes(walk.journal.produced())
        step.state_json = run_json_bytes(state)
        if failed:
            error = dict(self.returned.get("error") or {})
            step.error = str(error.get("message") or "the step failed")
            walk.failure = (run_code_named(error.get("code")), step.error)
        walk.run.current_stage = state.get("current_stage", walk.run.current_stage)
        walk.run.iteration_count = int(state.get("iteration_count", 0))
        walk.journal.tell(
            RunEventType.NODE_END,
            {
                "node": step.node,
                "step_id": str(step.id),
                "status": step.status,
                "usage": self.usage,
            },
        )
        self._record_checkpoint(step)
        walk.trace.end_step(step.error if failed else None)
        self.step = None
        walk.journal.step_id = None
        walk.commit()
        return walk.paused or failed or walk.cancelled()

    def _record_checkpoint(self, step: RunStepRow) -> None:
        """A checkpoint step: store the interrupt it holds, or the one it resolved at once."""
        walk = self.walk
        session = walk.session
        payload = self.returned.get("interrupt_payload")
        spec = workflow.latest_definition().graph.nodes().get(step.node)
        if payload:
            row = self._interrupt_row(step, payload)
            session.add(row)
            session.flush()
            walk.paused = True
            walk.journal.tell(
                RunEventType.INTERRUPT,
                {
                    "node": step.node,
                    "step_id": str(step.id),
                    "payload": {
                        "interrupt_id": str(row.id),
                        "prompt": row.prompt,
                        "options": payload["options"],
                        "questions": [
                            {"source": QuestionSource.DEFINITION, **question}
                            for question in payload["questions"]
                        ],
                        "review_artifacts": payload["review_artifacts"],
                    },
                },
            )
            return
        for outcome in self.returned.get("checkpoint_outcomes", []):
            if not outcome.get("automatic") or outcome.get("silent"):
                continue
            row = self._interrupt_row(
                step,
                {
                    "prompt": "" if spec is None else spec.get("prompt", ""),
                    "options": [] if spec is None else spec.get("options", []),
                    "questions": [] if spec is None else spec.get("questions", []),
                    "review_artifacts": [],
                },
            )
            row.status = InterruptStatus.RESOLVED
            row.resolved_at = utcnow()
            session.add(row)
            session.flush()
            session.add(
                HumanDecisionRow(
                    id=new_id(),
                    interrupt_id=row.id,
                    run_id=walk.run.id,
                    decided_by=None,
                    option=outcome["option"],
                    feedback=None,
                    answers_json=run_json_bytes({}),
                )
            )

    def _interrupt_row(self, step: RunStepRow, payload: Mapping[str, object]) -> InterruptRow:
        return InterruptRow(
            id=new_id(),
            run_id=self.walk.run.id,
            step_id=step.id,
            node=step.node,
            prompt=str(payload.get("prompt", "")),
            options_json=run_json_bytes(payload.get("options", [])),
            questions_json=run_json_bytes(payload.get("questions", [])),
            artifacts_json=run_json_bytes(payload.get("review_artifacts", [])),
        )

    def add_call(self, model_id: ModelId, usage: Usage) -> None:
        """A call of a model ended: its usage counts for the step and the run, and is stored."""
        self.flush_text()
        self.usage = add_usage(self.usage, usage)
        self.walk.run_usage = add_usage(self.walk.run_usage, usage)
        self.calls += 1
        self.model_id = model_id
        self.store_usage()

    def store_usage(self) -> None:
        """Write what the step and the run have cost so far to their rows."""
        if (step := self.step) is not None:
            step.usage_json, step.llm_calls = run_json_bytes(self.usage), self.calls
            step.model_id = self.model_id
        self.walk.run.usage_json = run_json_bytes(self.walk.run_usage)

    def buffer_text(self, text: str) -> None:
        """Text the model generates is stored in pieces of at most 200 ms of output."""
        self.text_buffer.append(text)
        if time.monotonic() - self.text_flushed_at >= TOKEN_GROUP_SECONDS:
            self.flush_text()

    def stream_note(self, note: Mapping[str, str]) -> None:
        """A note that the model has just written: kept with the step and sent at once."""
        if self.step is None:
            return
        self.walk.journal.add_notes([note])
        self.walk.commit()

    def flush_text(self) -> None:
        """Store the text collected since the last piece as one `token` event."""
        self.text_flushed_at = time.monotonic()
        if not self.text_buffer or self.step is None:
            self.text_buffer = []
            return
        text = "".join(self.text_buffer)
        self.text_buffer = []
        self.walk.journal.tell(
            RunEventType.TOKEN, {"node": self.step.node, "step_id": str(self.step.id), "text": text}
        )
        self.walk.commit()
