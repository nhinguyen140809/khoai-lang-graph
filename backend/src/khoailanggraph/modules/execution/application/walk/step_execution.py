"""One step of a run: its row from the moment its node begins, the text, notes and usage while the
node calls models, and at its end the items it produced, the state after it and the interrupt of a
checkpoint. The end of a step is saved when its node returns, before the graph keeps the state
after it."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules import workflow
from khoailanggraph.modules.execution.application.walk.project_refs import heard_persona
from khoailanggraph.modules.runs import MemoryScope, MemorySummary, ReviewRequest, RunStep
from khoailanggraph.modules.usage import CostEntry, CostSource, UsageTotals
from khoailanggraph.modules.workflow import NodeId, QuestionSource, StageName
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.aggregate_ids import parse_item_id
from khoailanggraph.shared.kernel.run_event_type import RunEventType
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.types.errors import run_code_named

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence
    from datetime import datetime

    from khoailanggraph.modules.execution.application.walk.graph_walker import NodeReturn
    from khoailanggraph.modules.execution.application.walk.run_walk import RunWalk
    from khoailanggraph.modules.workflow import REState, StepResult
    from khoailanggraph.shared.ids.id_source import IdSource
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
    from khoailanggraph.shared.types.model_id import ModelId

TOKEN_GROUP_SECONDS = 0.2
INTENT_ROUTER = workflow.node_ids.INTENT_ROUTER
# The nodes whose step speaks with one persona, named as the subject of the step.
PERSONA_NODES = frozenset({workflow.node_ids.INTERVIEWER, workflow.node_ids.PERSONA_AGENT})


@dataclass
class StepExecution:
    """The step in progress of one walk; between two steps it holds none."""

    walk: RunWalk
    step: RunStep | None = None
    # What the node of the step returned so far.
    returned: NodeReturn = field(default_factory=workflow.REStateUpdate)
    usage: UsageTotals = field(default_factory=UsageTotals)
    calls: int = 0
    model_id: ModelId | None = None
    started: float = 0.0
    text_buffer: list[str] = field(default_factory=list)
    text_flushed_at: float = 0.0
    # What the step that begins returned when it succeeded before from the same state; None when
    # it runs for the first time.
    replayed: Mapping[str, object] | None = None
    # The step that ended stopped the walk: it waits for the user, failed, or the run was
    # cancelled. The walk reads it once the graph kept the state after the step.
    stops_walk: bool = False
    # The step that ended in the thread of its node. Its span was opened in the thread of the
    # walk, which ends it there once the graph kept the state after the step.
    ended_step: RunStep | None = None

    def saved_update_of_step(self) -> Mapping[str, object] | None:
        """The update that the step which begins returned when it succeeded before."""
        return self.replayed

    def begin(self, node: NodeId) -> None:
        """The node is about to run: its step begins. A step that already succeeded from this
        state begins no new step: the walk takes back what it returned and writes nothing."""
        walk = self.walk
        run = walk.run
        step_seq = int(walk.state.get("step_seq", 0)) if walk.state is not None else 0
        self.replayed = walk.step_store.succeeded_update(run.id, step_seq)
        if self.replayed is not None:
            self.returned = {}
            return
        spec = workflow.definition_of_run(run.workflow_version).graph.nodes().get(node)
        node_stage = None if spec is None else spec.get("stage")
        state = walk.state
        subject = None
        if state is not None and node in PERSONA_NODES:
            subject = heard_persona(state, walk.open_changes().entries)
        sequence = run.begin_step(StageName(node_stage or run.current_stage))
        agent_role = None if spec is None else spec.get("agent_role")
        step = RunStep.begin(
            step_id=self.walk.new_id(),
            run_id=run.id,
            sequence=sequence,
            node=node,
            agent_role=None if agent_role is None else AgentRole(agent_role),
            stage=run.current_stage,
            iteration=int(state["iteration_count"]) if state is not None else 0,
            subject_item_id=parse_item_id(str(subject["item_id"])) if subject else None,
            now=self.walk.clock(),
            step_seq=step_seq,
        )
        walk.step_store.add(step)
        self.step = step
        walk.trace.begin_step(step)
        self.started = walk.monotonic_clock()
        self.text_buffer = []
        self.returned = {}
        self.usage = UsageTotals()
        self.calls = 0
        self.model_id = None
        journal = walk.journal
        journal.begin_node(step, step.agent_role)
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

    def _name_project(self, step: RunStep) -> None:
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

    def _hand_messages_to_router(self, step: RunStep) -> None:
        """The messages that wait are delivered to the intent router in this step."""
        waiting = self.walk.pending_messages()
        self.walk.thread_messages.deliveries.mark_delivered(
            [message.id for message in waiting], step.id
        )
        for message in waiting:
            self.walk.journal.tell(
                RunEventType.MESSAGE_DELIVERED,
                {"message_id": str(message.id), "step_id": str(step.id), "node": INTENT_ROUTER},
            )
        if waiting:
            self.walk.give_to_router(waiting)

    def end_replay(self) -> bool:
        """The step that ran again ended with what it returned before. Returns True when the walk
        must stop here: the step stopped it at a review that still waits, or the run was
        cancelled."""
        replayed, self.replayed = self.replayed, None
        if replayed is None:
            return False
        self.walk.paused = bool(replayed.get("interrupt_payload"))
        return self.walk.paused or self.walk.cancelled()

    def record(self, began_from: REState, update: NodeReturn) -> None:
        """The node of the step returned `update`: the step ends and is saved with the state after
        it, in one transaction."""
        self.returned = update
        after = workflow.checked_state(workflow.state_after(began_from, update))
        self.stops_walk = self.finish(after)

    def take_stop(self) -> bool:
        """The step that ended: its span ends, and whether it stops the walk is told once."""
        if self.ended_step is not None:
            self.walk.trace.end_step(self.ended_step.error)
            self.ended_step = None
        stops, self.stops_walk = self.stops_walk, False
        return stops

    def finish(self, state: REState) -> bool:
        """The step ended with `state`: record it. Returns True when the walk must stop here."""
        walk = self.walk
        step = self.step
        if step is None:
            return False
        failed = self.returned.get("status") == RunStatus.FAILED
        self.store_calls()
        if not failed:
            walk.result_store.save(walk.results)
        recap = next((r.recap for r in reversed(walk.results) if r.recap is not None), None)
        if not failed:
            for summary in summaries_made(
                walk.results, step.id, walk.run.project_id, walk.new_id, walk.clock()
            ):
                walk.memory_summaries.add(summary)
        _forget_results(walk.results)
        produced = [dict(ref) for ref in walk.journal.produced()]
        if failed:
            error = dict(self.returned.get("error") or {})
            message = str(error.get("message") or "the step failed")
            step.fail(self.walk.clock(), message, produced)
            walk.fail(run_code_named(error.get("code")), message)
        else:
            step.succeed(self.walk.clock(), produced, recap)
        walk.step_store.save(step)
        walk.step_store.keep_state(step.id, state, None if failed else self.returned)
        walk.run.reach(
            StageName(state.get("current_stage", walk.run.current_stage)),
            int(state.get("iteration_count", 0)),
        )
        walk.journal.tell(
            RunEventType.NODE_END,
            {
                "node": step.node,
                "step_id": str(step.id),
                "status": step.status,
                "usage": asdict(self.usage),
            },
        )
        self._record_checkpoint(step)
        self.ended_step = step
        self.step = None
        walk.journal.step = None
        walk.commit()
        return walk.paused or failed or walk.cancelled()

    def _record_checkpoint(self, step: RunStep) -> None:
        """A checkpoint step: store the interrupt it holds, or the one it resolved at once."""
        walk = self.walk
        payload = self.returned.get("interrupt_payload")
        spec = workflow.definition_of_run(walk.run.workflow_version).graph.nodes().get(step.node)
        if payload:
            review = self._review_request(
                step,
                prompt=str(payload.get("prompt", "")),
                options=payload["options"],
                questions=payload["questions"],
                review_artifacts=payload["review_artifacts"],
            )
            interrupt_id = walk.interrupts.ask(review)
            walk.paused = True
            walk.journal.tell(
                RunEventType.INTERRUPT,
                {
                    "node": step.node,
                    "step_id": str(step.id),
                    "payload": {
                        "interrupt_id": str(interrupt_id),
                        "prompt": review.prompt,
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
            review = self._review_request(
                step,
                prompt="" if spec is None else spec.get("prompt", ""),
                options=[] if spec is None else spec.get("options", []),
                questions=[] if spec is None else spec.get("questions", []),
                review_artifacts=[],
            )
            walk.interrupts.answer_at_once(review, outcome["option"], self.walk.clock())

    def _review_request(
        self,
        step: RunStep,
        *,
        prompt: str,
        options: Sequence[Mapping[str, object]],
        questions: Sequence[Mapping[str, object]],
        review_artifacts: Sequence[Mapping[str, object]],
    ) -> ReviewRequest:
        return ReviewRequest(
            run_id=self.walk.run.id,
            step_id=step.id,
            node=step.node,
            prompt=prompt,
            options=options,
            questions=questions,
            review_artifacts=review_artifacts,
        )

    def add_call(self, model_id: ModelId, usage: UsageTotals) -> None:
        """A call of a model ended: its usage counts for the step and the run, and is stored."""
        self.flush_text()
        self.usage = self.usage.plus(usage)
        self.walk.run_usage = self.walk.run_usage.plus(usage)
        self.calls += 1
        self.model_id = model_id
        self.store_calls()
        self.record_cost(model_id, usage)

    def record_cost(self, model_id: ModelId, usage: UsageTotals) -> None:
        """Keep what a call cost the user in the ledger of the costs, as a cost of its step."""
        if (step := self.step) is None:
            return
        run = self.walk.run
        self.walk.costs.record(
            CostEntry(
                user_id=run.started_by,
                project_id=run.project_id,
                source=CostSource.RUN_STEP,
                source_id=step.id,
                agent_role=step.agent_role,
                model_id=model_id,
                usage=usage,
                occurred_at=self.walk.clock(),
            )
        )

    def store_calls(self) -> None:
        """Write the calls that the step made so far, and the model of the last one, to its row."""
        if (step := self.step) is not None:
            step.record_calls(self.model_id, self.calls)
            self.walk.step_store.save(step)

    def buffer_text(self, text: str) -> None:
        """Text the model generates is stored in pieces of at most 200 ms of output."""
        self.text_buffer.append(text)
        if self.walk.monotonic_clock() - self.text_flushed_at >= TOKEN_GROUP_SECONDS:
            self.flush_text()

    def stream_note(self, note: Mapping[str, str]) -> None:
        """A note that the model has just written: kept with the step and sent at once."""
        if self.step is None:
            return
        self.walk.journal.add_notes([note])
        self.walk.commit()

    def flush_text(self) -> None:
        """Store the text collected since the last piece as one `token` event."""
        self.text_flushed_at = self.walk.monotonic_clock()
        if not self.text_buffer or self.step is None:
            self.text_buffer = []
            return
        text = "".join(self.text_buffer)
        self.text_buffer = []
        self.walk.journal.tell(
            RunEventType.TOKEN, {"node": self.step.node, "step_id": str(self.step.id), "text": text}
        )
        self.walk.commit()


def _forget_results(results: list[StepResult]) -> None:
    """Forget the results of a step that ended: the change set of each is its own, so what was not
    saved leaves the project as it was."""
    results.clear()


def summaries_made(
    results: Sequence[StepResult],
    step_id: UUID,
    project_id: ProjectId,
    new_id: IdSource,
    now: datetime,
) -> list[MemorySummary]:
    """The summaries that the step `step_id` made, as Runs keeps them: saved with the step, so
    that they are kept or lost with it."""
    return [
        MemorySummary(
            id=new_id(),
            project_id=project_id,
            scope=MemoryScope(
                kind=made.scope.kind,
                scope_id=UUID(made.scope.scope_id),
                agent_role=made.scope.agent_role,
            ),
            first_source_id=UUID(made.summary.first_source_id),
            last_source_id=UUID(made.summary.last_source_id),
            content=made.summary.content,
            model_id=made.model_id,
            prompt_version=made.prompt_version,
            created_in_step_id=step_id,
            created_at=now,
        )
        for result in results
        for made in result.summaries
    ]
