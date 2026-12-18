"""The run executor: walks the workflow of a run, one step at a time, and records every step.

A run executes on a thread of the API process (or inside the request in `inline` mode). Each step
is stored as it ends: the step row with its usage, the items it produced and the workflow state
after it, the events of the stream, and the interrupt of a checkpoint that waits for the user.
Because the state after every step is stored, nothing has to stay alive while a run waits:

- a **start** walks from the entry rule of the workflow (the planner for the first run of a
  project, the intent router for every later run);
- a **resume** builds the state after a checkpoint from the decision of the user and walks on from
  the node that the chosen option leads to;
- a **retry** walks from the state saved before a step of another run.

Between two steps the executor checks the run for a cancel, the step limit and the messages that
the user sent meanwhile; a message that waits is handed to the intent router before the next node.
Before every call to a model the cost limit of the run and the budget of the user are checked and
afterwards the usage is added, see `UsageGate`.
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, cast

import structlog
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session  # noqa: TC002 - runtime type of the session factory

from khoailanggraph.agents.requirements_engineering import definition as workflow_definition
from khoailanggraph.agents.requirements_engineering import review, routing
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.ports import RunLimitError
from khoailanggraph.agents.requirements_engineering.state import REState, make_initial_state
from khoailanggraph.domain.run_config import DEFAULT_MAX_STEPS
from khoailanggraph.domain.statuses import (
    UNFINISHED_RUN_STATUSES,
    InterruptStatus,
    MessageAuthor,
    MessageDelivery,
    RunStatus,
    StepStatus,
)
from khoailanggraph.features.artifacts.models import ArtifactRow
from khoailanggraph.features.artifacts.service import SqlArtifactSink
from khoailanggraph.features.documents.service import sync_latest_texts
from khoailanggraph.features.me.models import UserRow
from khoailanggraph.features.projects.models import ProjectRow
from khoailanggraph.features.runs import config as run_config_rules
from khoailanggraph.features.runs import messages, restore, service
from khoailanggraph.features.runs import usage as run_usage_totals
from khoailanggraph.features.runs.models import (
    DirectiveRow,
    HumanDecisionRow,
    InterruptRow,
    RunEventRow,
    RunRow,
    RunStepRow,
)
from khoailanggraph.features.threads.models import MessageRow, ThreadRow
from khoailanggraph.features.threads.sequence import add_message_sync
from khoailanggraph.llm import reset_model_cache
from khoailanggraph.llm.note_stream import NoteStream
from khoailanggraph.llm.usage import Usage, add_usage, zero_usage
from khoailanggraph.platform.clock import utcnow
from khoailanggraph.platform.db import make_sync_session_factory
from khoailanggraph.platform.ids import UUID, new_id
from khoailanggraph.platform.origin import Origin
from khoailanggraph.settings import RunExecution, Settings
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from sqlalchemy import Engine

    from khoailanggraph.agents.requirements_engineering.ports import DirectiveItem

# The state fields that hold the items of a kind, and the state fields that hold an artifact.
ITEM_FIELDS = {
    "observations": ("research_corpus", "stakeholder_observation"),
    "personas": ("persona_catalog", "persona"),
    "raw_requirements": ("interview_transcript", "raw_requirement"),
    "analyzed_requirements": ("requirements_analysis", "analyzed_requirement"),
    "latent_needs": ("requirements_analysis", "latent_need"),
    "assumptions": ("requirements_analysis", "assumption"),
    "ambiguities": ("requirements_analysis", "ambiguity_issue"),
    "conflicts": ("requirements_analysis", "conflict"),
    "requirement_specification": ("requirement_specification", "spec_requirement"),
    "product_backlog": ("product_backlog", "backlog_item"),
}
ARTIFACT_FIELDS = {
    "elicitation_plan": "elicitation_plan",
    "research_corpus": "research_corpus",
    "validation_report": "validation_report",
}
PROJECT_NAME_LENGTH = 60
# The earlier messages that the router reads: how many, and how much of each.
HISTORY_MESSAGES = 8
HISTORY_LINE_LENGTH = 300
TOKEN_GROUP_SECONDS = 0.2
ENTRY_NODES = {"planner", "intent_router"}


def _dumps(value: Any) -> bytes:  # noqa: ANN401 - older than the rule
    return json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")


def _loads(blob: bytes | None) -> Any:  # noqa: ANN401 - older than the rule
    return json.loads((blob or b"null").decode("utf-8"))


def _error_code(value: object) -> ErrorCode:
    """The code a step failed with; a value that is not a known code counts as a node failure."""
    try:
        return ErrorCode(str(value))
    except ValueError:
        return ErrorCode.NODE_FAILED


class RunExecutor:
    """Where the jobs of the runs execute: on a thread of the process, or inline."""

    def __init__(self, mode: RunExecution) -> None:
        self.inline = mode == RunExecution.INLINE
        self._threads: list[threading.Thread] = []

    async def submit(self, job: Callable[[], None]) -> None:
        """Start a job. Inline mode waits for it to end or to pause at a review."""
        if self.inline:
            await asyncio.to_thread(job)
            return
        thread = threading.Thread(target=job, daemon=True, name="run-executor")
        self._threads = [alive for alive in self._threads if alive.is_alive()]
        self._threads.append(thread)
        thread.start()

    def wait(self, timeout: float = 30.0) -> None:
        """Wait for the jobs that are running, up to a time limit (a planned stop of the API)."""
        for thread in list(self._threads):
            thread.join(timeout)


class DirectiveSink:
    """Records the directives that the nodes issue, with the step that issued them."""

    def __init__(self, session: Session, step_id: Callable[[], UUID | None]) -> None:
        self.session = session
        self.step_id = step_id

    def create_directive(  # noqa: PLR0913 - older than the rule
        self,
        run_id: str,
        kind: str,
        *,
        target_node: str,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
    ) -> str:
        """Store a directive issued by the current step and return its id."""
        row = DirectiveRow(
            id=new_id(),
            run_id=UUID(run_id),
            kind=kind,
            issued_by_step_id=self.step_id(),
            target_node=target_node,
            iteration=iteration,
            instruction=instruction,
            items_json=_dumps(items),
            details_json=_dumps({}),
        )
        self.session.add(row)
        self.session.flush()
        return str(row.id)

    def read_directive(self, directive_id: str) -> Any:  # noqa: ANN401 - older than the rule
        """The directive with this id as the nodes read it, or None when there is none."""
        row = self.session.get(DirectiveRow, UUID(directive_id))
        if row is None:
            return None
        return {
            "id": str(row.id),
            "kind": row.kind,
            "target_node": row.target_node,
            "iteration": row.iteration,
            "instruction": row.instruction,
            "item_ids": [str(entry["item_id"]) for entry in _loads(row.items_json) or []],
        }


class UsageGate:
    """Around every call to a model: the limits before it, the usage after it."""

    def __init__(self, walker: RunWalker) -> None:
        self.walker = walker
        # Reads the notes of the answer that the model writes now; each call starts a new one.
        self.notes = NoteStream()

    def before_call(self, role: str) -> None:  # noqa: ARG002, D102 - older than the rule
        self.notes = NoteStream()
        walker = self.walker
        limit_seconds = walker.settings.runs.node_timeout_seconds
        if walker.step is not None and time.monotonic() - walker.step_started > limit_seconds:
            msg = messages.STEP_TOO_LONG.format(seconds=limit_seconds)
            raise RunLimitError(ErrorCode.TIMEOUT, msg)
        # What the node wrote so far is saved before the wait for the model, so the stream shows
        # it and no write lock is held while the model works.
        walker.commit()
        spent = walker.run_usage["cost_usd"]
        limit = walker.config.get("max_cost_usd")
        if limit is not None and spent >= float(limit):
            msg = messages.RUN_COST_LIMIT.format(limit=limit)
            raise RunLimitError(ErrorCode.COST_LIMIT_EXCEEDED, msg)
        budget = walker.month_budget
        if budget is not None and walker.month_before + spent >= budget:
            msg = messages.MONTH_BUDGET_SPENT.format(budget=budget)
            raise RunLimitError(ErrorCode.BUDGET_EXCEEDED, msg)

    def record_text(self, role: str, text: str) -> None:  # noqa: ARG002, D102 - older than the rule
        self.walker.buffer_text(text)
        # A note is sent as soon as the model has written it, not when the whole answer is done.
        for note in self.notes.feed(text):
            self.walker.stream_note(note)

    def record_call(self, role: str, model_id: str, usage: Usage) -> None:  # noqa: ARG002, D102 - older than the rule
        walker = self.walker
        walker.flush_text()
        walker.step_usage = add_usage(walker.step_usage, usage)
        walker.run_usage = add_usage(walker.run_usage, usage)
        walker.step_calls += 1
        walker.step_model = model_id


@dataclass
class RunWalker:
    """One walk of one run over its own database session."""

    engine: Engine
    run_id: UUID
    settings: Settings
    session: Session = field(init=False)
    run: RunRow = field(init=False)
    thread: ThreadRow = field(init=False)
    project: ProjectRow = field(init=False)
    sink: SqlArtifactSink = field(init=False)
    config: dict[str, Any] = field(default_factory=dict)
    state: REState | None = None
    step: RunStepRow | None = None
    chunk: dict[str, Any] = field(default_factory=dict)
    step_usage: Usage = field(default_factory=zero_usage)
    step_calls: int = 0
    step_model: str | None = None
    run_usage: Usage = field(default_factory=zero_usage)
    month_before: float = 0.0
    month_budget: float | None = None
    paused: bool = False
    failure: tuple[ErrorCode, str] | None = None
    pending_for_router: list[dict[str, str]] = field(default_factory=list)
    step_started: float = 0.0
    text_buffer: list[str] = field(default_factory=list)
    text_flushed_at: float = 0.0

    # — entry points —
    def execute(self, resume_interrupt: UUID | None = None) -> UUID | None:
        """Walk the run to its end or to the next review; returns the run that the pending
        messages of the thread started when this one succeeded, if any."""
        reset_model_cache()
        factory = make_sync_session_factory(self.engine)
        with factory() as session:
            self.session = session
            run = session.get(RunRow, self.run_id)
            if run is None or run.status not in {RunStatus.QUEUED, RunStatus.RUNNING}:
                return None
            self.run = run
            self.thread = cast("ThreadRow", session.get(ThreadRow, run.thread_id))
            self.project = cast("ProjectRow", session.get(ProjectRow, run.project_id))
            self.config = _loads(run.run_config_json)
            self.run_usage = run_usage_totals.usage_of(run.usage_json)
            self._load_budget()
            self.sink = SqlArtifactSink(self.engine, run_id=run.id, thread_id=self.thread.id)
            self.sink.bind(session)
            run.status = RunStatus.RUNNING
            run.started_at = run.started_at or utcnow()
            try:
                state = self._entry(resume_interrupt)
                self.commit()
                self._walk(state)
            except Exception as exc:  # noqa: BLE001 - older than the rule
                session.rollback()
                self._fail_unexpected(exc)
            return self._finish()

    def _load_budget(self) -> None:
        user = self.session.get(UserRow, self.run.started_by)
        runs = self.settings.runs
        budget = user.monthly_budget_usd if user is not None else None
        self.month_budget = budget if budget is not None else runs.default_monthly_budget_usd
        start, end = run_usage_totals.month_bounds()
        others = self.session.scalars(
            run_usage_totals.runs_of_user_in(self.run.started_by, start, end).where(
                RunRow.id != self.run.id
            )
        ).all()
        self.month_before = run_usage_totals.total_usage(list(others))["cost_usd"]

    # — the state a walk begins with —
    def _entry(self, resume_interrupt: UUID | None) -> REState:
        """The state the walk begins with; its `start_at` names the node to begin at."""
        retry = _loads(self.run.input_json) or {}
        if resume_interrupt is not None:
            return self._resumed_state(resume_interrupt)
        if retry.get("retry_from_step_id"):
            return self._retried_state(UUID(str(retry["retry_from_step_id"])))
        return self._started_state()

    def _user_messages(self, *where: Any) -> list[MessageRow]:  # noqa: ANN401 - older than the rule
        """The messages of the user that match `where`, in the order they were sent."""
        return list(
            self.session.scalars(
                select(MessageRow)
                .where(MessageRow.author == MessageAuthor.USER, *where)
                .order_by(MessageRow.sequence)
            ).all()
        )

    def _for_router(self, messages: list[MessageRow]) -> None:
        """The intent router of this walk reads `messages`, each of them. The list is changed in
        place: the config of the graph holds it."""
        self.pending_for_router[:] = [
            {"id": str(message.id), "content": message.content} for message in messages
        ]

    def _started_state(self) -> REState:
        sent = self._user_messages(MessageRow.run_id == self.run.id)
        starting = sent[0] if sent else None
        first_message = (
            self.session.get(MessageRow, self.project.initial_message_id)
            if self.project.initial_message_id
            else starting
        )
        intent = first_message.content if first_message is not None else ""
        first_run = starting is not None and self.project.initial_message_id == starting.id
        state = make_initial_state(str(self.project.id), intent, self.config, first_run=first_run)
        # Every run begins at the intent router, which reads the messages the run starts with: the
        # first message is the idea itself, and later ones say what to do next.
        self._for_router(sent)
        if not first_run:
            cast("dict[str, Any]", state).update(self._project_refs())
            state["current_stage"] = self.run.current_stage
            state["start_at"] = "intent_router"
        return state

    def _project_refs(self) -> dict[str, Any]:
        """The references to the documents the project holds now, for a run that continues work."""
        refs: dict[str, Any] = {}
        project = str(self.project.id)
        for name, kind in ARTIFACT_FIELDS.items():
            record = self.sink.read_artifact(project, kind)
            if record is not None:
                refs[name] = self._artifact_ref(record)
        for name, (artifact_kind, item_kind) in ITEM_FIELDS.items():
            record = self.sink.read_artifact(project, artifact_kind)
            if record is None:
                continue
            refs[name] = [
                {
                    "item_id": entry["item_id"],
                    "kind": entry["kind"],
                    "key": entry["key"],
                    "version": entry["version"],
                }
                for entry in record["items"]
                if entry["kind"] == item_kind
            ]
        transcripts = self.session.scalars(
            select(ArtifactRow).where(
                ArtifactRow.project_id == self.project.id,
                ArtifactRow.kind == "interview_transcript",  # noqa: PLR2004 - older than the rule
            )
        ).all()
        refs["interview_transcripts"] = [
            {
                "artifact_id": str(row.id),
                "kind": row.kind,
                "title": row.title,
                "version": row.version,
            }
            for row in transcripts
        ]
        return refs

    @staticmethod
    def _artifact_ref(record: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "artifact_id": record["artifact_id"],
            "kind": record["kind"],
            "title": record["title"],
            "version": record["version"],
        }

    def _resumed_state(self, interrupt_id: UUID) -> REState:  # noqa: C901, PLR0912, PLR0915 - older than the rule
        """The state after a checkpoint with the decision of the user in it, ready to walk on."""
        interrupt = self.session.get(InterruptRow, interrupt_id)
        decision = self.session.scalar(
            select(HumanDecisionRow).where(HumanDecisionRow.interrupt_id == interrupt_id)
        )
        if interrupt is None or decision is None or interrupt.step_id is None:
            msg = "the run has no decided interrupt to continue from"
            raise ValueError(msg)
        step = self.session.get(RunStepRow, interrupt.step_id)
        if step is None or step.state_json is None:
            msg = "the step of the interrupt saved no state"
            raise ValueError(msg)
        state = cast("REState", _loads(step.state_json))
        option = str(decision.option or "")
        asked, given = _loads(interrupt.questions_json) or [], _loads(decision.answers_json) or {}
        outcome = review.answered_outcome(interrupt.node, option, decision.feedback, asked, given)
        state["checkpoint_outcomes"] = [*state["checkpoint_outcomes"], outcome]
        feedback = outcome["feedback"]
        if feedback:
            state["human_feedback"] = [*state["human_feedback"], feedback]
        answers = _loads(decision.answers_json or b"{}")
        prompts = {
            str(q.get("key")): str(q.get("prompt", q.get("key")))
            for q in _loads(interrupt.questions_json or b"[]")
        }
        clarifications = []
        for key, answer in (answers or {}).items():
            if not isinstance(answer, dict):
                continue
            text = answer.get("text") or ", ".join(answer.get("choice_keys") or [])
            if not text and answer.get("number") is not None:
                text = str(answer.get("number"))
            if text:
                clarifications.append(f"- {prompts.get(str(key), str(key))}: {text}")
        state["status"] = "running"
        state["interrupt_payload"] = None
        chosen: dict[str, Any] = next(
            (entry for entry in _loads(interrupt.options_json) if entry["key"] == option), {}
        )
        self.sink.user_id = decision.decided_by
        if chosen.get("approves"):
            for ref in _loads(interrupt.artifacts_json) or []:
                self.sink.approve_artifact(str(ref["artifact_id"]))
        target = routing.next_after_checkpoint(interrupt.node, state)
        self._settle_asked_idea(interrupt.node, target, state, clarifications)
        if option == routing.OTHER_OPTION:
            # Something else: the words of the user are a message of the thread, which goes to the
            # intent router, and the router writes the directive for the step that does the work.
            self._say_something_else(decision.feedback or "")
        elif option and not chosen.get("approves"):
            directive = DirectiveRow(
                id=new_id(),
                run_id=self.run.id,
                kind="rework",
                human_decision_id=decision.id,
                target_node=target,
                iteration=int(state["iteration_count"]),
                instruction=feedback or str(chosen.get("label", option)),
                items_json=_dumps(
                    [
                        {"item_id": str(entry["item_id"]), "role": "edited"}
                        for entry in _loads(decision.modified_items_json) or []
                    ]
                ),
                details_json=_dumps({}),
            )
            self.session.add(directive)
            self.session.flush()
            state["rework_directives"] = [*state["rework_directives"], str(directive.id)]
        state["start_at"] = target
        self.run.current_stage = str(state["current_stage"])
        return state

    @staticmethod
    def _settle_asked_idea(
        node: str, target: str, state: REState, clarifications: list[str]
    ) -> None:
        """What the user answered to questions that no review follows.

        Questions asked about the idea before the research begin become part of the idea that the
        research and the interviews read. Questions asked about a message go back to the router
        with the message, so that it reads the message together with the answers, even when the
        user left them blank."""
        spec = workflow_definition.nodes().get(node, {})
        if spec.get("purpose") != "ask" or "asks_before" in spec:  # noqa: PLR2004 - older than the rule
            return
        text = "\n\nClarifications from the user:\n" + "\n".join(clarifications)
        if target == "intent_router":  # noqa: PLR2004 - older than the rule
            briefs = dict(state.get("review_briefs", {}))
            brief = dict(briefs.get(node, {}))
            brief["answered_message"] = str(brief.get("message", "")) + (
                text if clarifications else "\n\n(The user left the questions unanswered.)"
            )
            state["review_briefs"] = {**briefs, node: brief}
        elif clarifications:
            state["initial_intent"] = str(state.get("initial_intent", "")) + text

    def _say_something_else(self, text: str) -> None:
        """The answer of the user that no option says, as their message in the thread: it waits for
        the intent router, which reads it at the start of the walk."""
        add_message_sync(
            self.session,
            self.thread.id,
            lambda sequence: MessageRow(
                thread_id=self.thread.id,
                sequence=sequence,
                author=MessageAuthor.USER,
                content=text,
                delivery=MessageDelivery.PENDING,
            ),
        )
        self.thread.last_message_at = utcnow()
        self.session.flush()

    def _step_before(self, step: RunStepRow) -> RunStepRow | None:
        """The step that saved the state a step began with, which may belong to an earlier run.

        A run that retries starts its own steps at one, so the first of them began with the state
        saved by the step before the one that its run retried from, in the run it retried.
        """
        previous = self.session.scalar(
            select(RunStepRow).where(
                RunStepRow.run_id == step.run_id,
                RunStepRow.sequence == step.sequence - 1,
            )
        )
        if previous is not None:
            return previous
        run = self.session.get(RunRow, step.run_id)
        retried_from = (_loads(run.input_json) or {}).get("retry_from_step_id") if run else None
        if not retried_from:
            return None
        retried = self.session.get(RunStepRow, UUID(str(retried_from)))
        return self._step_before(retried) if retried is not None else None

    def _retried_state(self, from_step_id: UUID) -> REState:
        """The state saved before a step of another run, to walk from that step again."""
        original = self.session.get(RunStepRow, from_step_id)
        if original is None:
            msg = "the step to retry from does not exist"
            raise ValueError(msg)
        previous = self._step_before(original)
        if previous is None or previous.state_json is None:
            sent = self._user_messages(MessageRow.run_id == original.run_id)
            starting = sent[0] if sent else None
            first = (
                self.session.get(MessageRow, self.project.initial_message_id)
                if self.project.initial_message_id
                else starting
            )
            state = make_initial_state(
                str(self.project.id),
                first.content if first is not None else "",
                self.config,
                first_run=starting is not None and self.project.initial_message_id == starting.id,
            )
            if original.node == "intent_router":  # noqa: PLR2004 - older than the rule
                self._for_router(sent)
        else:
            state = cast("REState", _loads(previous.state_json))
            state["status"] = "running"
            state["error"] = None
            state["interrupt_payload"] = None
            state["run_config"] = self.config
            if original.node == "intent_router":  # noqa: PLR2004 - older than the rule
                # The step read the messages that were handed to it; its retry reads them again.
                self._for_router(
                    self._user_messages(MessageRow.delivered_in_step_id == original.id)
                )
        state["start_at"] = original.node
        restore.bring_back(
            self.session,
            self.project.id,
            original,
            Origin(actor="user", user_id=self.run.started_by, run_id=self.run.id),
        )
        return state

    # — the walk —
    def _walk(self, state: REState) -> None:  # noqa: C901, PLR0912 - older than the rule
        graph = build_re_graph()
        sink_config = self._graph_config()
        while True:
            restart = False
            self.state = state
            for mode, payload in cast("Any", graph).stream(
                state,
                stream_mode=["tasks", "updates", "values"],
                config=sink_config,
            ):
                if mode == "tasks":  # noqa: PLR2004 - older than the rule
                    task = cast("dict[str, Any]", payload)
                    if "input" in task:  # noqa: PLR2004 - older than the rule
                        verdict = self._on_task_start(str(task["name"]))
                        if verdict == "stop":  # noqa: PLR2004 - older than the rule
                            return
                        if verdict == "router":  # noqa: PLR2004 - older than the rule
                            restart = True
                            break
                elif mode == "updates":  # noqa: PLR2004 - older than the rule
                    for node, chunk in cast("dict[str, Any]", payload).items():
                        if node not in {"__interrupt__", "__end__"}:
                            self.chunk.update(chunk or {})
                else:
                    self.state = cast("REState", payload)
                    if self.step is not None and self._on_step_done():
                        return
            if not restart:
                return
            state = cast("REState", dict(self.state or state))  # type: ignore[unreachable]
            state["start_at"] = "intent_router"

    def _graph_config(self) -> dict[str, Any]:
        engine = self.engine
        return {
            "recursion_limit": max(int(self.config.get("max_steps", DEFAULT_MAX_STEPS)) * 2, 50),
            "configurable": {
                "run_id": str(self.run.id),
                "artifact_sink": self.sink,
                "directive_sink": DirectiveSink(
                    self.session, lambda: self.step.id if self.step is not None else None
                ),
                "llm_gate": UsageGate(self),
                "models": self.config.get("models", {}),
                "pending_messages": self.pending_for_router,
                "message_history": self._message_history(),
                "research_search": self.tool(
                    "research_search",
                    service.make_research_search(self.settings),
                    lambda queries, options=None: {
                        "queries": list(queries),
                        **({"options": dict(options)} if options else {}),
                    },
                ),
                "project_documents": self.tool(
                    "project_documents",
                    lambda project_id: sync_latest_texts(engine, UUID(str(project_id))),
                    lambda project_id: {"project_id": str(project_id)},
                ),
            },
        }

    def _message_history(self) -> list[str]:
        """The last messages of the thread before the ones the router reads now, oldest first, one
        line each, so that the router knows what was said and done until now."""
        waiting = {entry["id"] for entry in self.pending_for_router}
        rows = self.session.scalars(
            select(MessageRow)
            .where(MessageRow.thread_id == self.thread.id)
            .order_by(MessageRow.sequence.desc())
            .limit(HISTORY_MESSAGES + len(waiting))
        ).all()
        lines = []
        for row in reversed(rows):
            if str(row.id) in waiting:
                continue
            who = (
                MessageAuthor.USER
                if row.author == MessageAuthor.USER
                else f"agent ({row.agent_role or 'workflow'})"
            )
            lines.append(f"{who}: {' '.join(row.content.split())[:HISTORY_LINE_LENGTH]}")
        return lines[-HISTORY_MESSAGES:]

    def buffer_text(self, text: str) -> None:
        """Text the model generates is stored in pieces of at most 200 ms of output."""
        self.text_buffer.append(text)
        if time.monotonic() - self.text_flushed_at >= TOKEN_GROUP_SECONDS:
            self.flush_text()

    def stream_note(self, note: Mapping[str, str]) -> None:
        """A note that the model has just written: kept with the step and sent at once."""
        if self.step is None:
            return
        self.sink.add_notes([note])
        self.commit()

    def flush_text(self) -> None:
        """Store the text collected since the last piece as one `token` event."""
        self.text_flushed_at = time.monotonic()
        if not self.text_buffer or self.step is None:
            self.text_buffer = []
            return
        text = "".join(self.text_buffer)
        self.text_buffer = []
        self.sink.emit(
            "token",
            {"node": self.step.node, "step_id": str(self.step.id), "text": text},
            step_id=self.step.id,
        )
        self.commit()

    def tool(
        self, name: str, call: Callable[..., Any], describe: Callable[..., dict[str, Any]]
    ) -> Callable[..., Any]:
        """A tool of the run: each call is an event, and it may take only so long."""

        def run(*args: Any) -> Any:  # noqa: ANN401 - older than the rule
            if self.step is not None:
                self.sink.emit(
                    "tool_call",
                    {
                        "node": self.step.node,
                        "step_id": str(self.step.id),
                        "tool": name,
                        "args": describe(*args),
                    },
                    step_id=self.step.id,
                )
                self.commit()
            pool = ThreadPoolExecutor(max_workers=1)
            future = pool.submit(call, *args)
            limit = self.settings.runs.tool_timeout_seconds
            try:
                return future.result(timeout=limit)
            except FutureTimeout:
                msg = messages.TOOL_TOO_LONG.format(tool=name, seconds=limit)
                raise RunLimitError(ErrorCode.TIMEOUT, msg) from None
            finally:
                pool.shutdown(wait=False)

        return run

    def _cancelled(self) -> bool:
        self.session.refresh(self.run, attribute_names=["status"])
        return self.run.status == RunStatus.CANCELLED

    def _pending_messages(self) -> list[MessageRow]:
        return list(
            self.session.scalars(
                select(MessageRow)
                .where(
                    MessageRow.thread_id == self.thread.id,
                    MessageRow.author == MessageAuthor.USER,
                    MessageRow.delivery == MessageDelivery.PENDING,
                )
                .order_by(MessageRow.sequence)
            ).all()
        )

    def _on_task_start(self, node: str) -> str:
        """A node is about to run: the safe point before it, then its step. Returns `stop`, `router`
        (the pending messages go to the intent router first) or an empty string."""
        if self._cancelled():
            return "stop"
        if node != "intent_router" and self._pending_messages():  # noqa: PLR2004 - older than the rule
            return "router"
        if self.run.step_count >= int(self.config.get("max_steps", DEFAULT_MAX_STEPS)):
            self.failure = (
                ErrorCode.STEP_LIMIT_EXCEEDED,
                f"The run reached its limit of {self.config.get('max_steps')} steps.",
            )
            return "stop"
        self._begin_step(node)
        return ""

    def _begin_step(self, node: str) -> None:
        spec = workflow_definition.nodes().get(node, {})
        state = self.state
        subject: dict[str, Any] | None = None
        if state is not None and node in {"interviewer", "persona_agent"}:
            personas = state.get("personas", [])
            index = int(state.get("active_persona_index", 0))
            subject = cast("dict[str, Any]", personas[index]) if index < len(personas) else None
        step = RunStepRow(
            id=new_id(),
            run_id=self.run.id,
            sequence=self.run.step_count + 1,
            node=node,
            agent_role=spec.get("agent_role"),
            stage=str(spec.get("stage") or self.run.current_stage),
            status=StepStatus.RUNNING,
            iteration=int(state["iteration_count"]) if state is not None else 0,
            subject_item_id=UUID(str(subject["item_id"])) if subject else None,
            started_at=utcnow(),
        )
        self.session.add(step)
        self.run.step_count = step.sequence
        self.run.current_stage = step.stage
        self.session.flush()
        self.step = step
        self.step_started = time.monotonic()
        self.text_buffer = []
        self.chunk = {}
        self.step_usage = zero_usage()
        self.step_calls = 0
        self.step_model = None
        self.sink.step_id = step.id
        self.sink.emit(
            "node_start",
            {
                "node": node,
                "step_id": str(step.id),
                "agent_role": step.agent_role,
                "stage": step.stage,
                "iteration": step.iteration,
                "persona_key": subject["key"] if subject else None,
            },
            step_id=step.id,
        )
        self._name_project(step)
        if node == "intent_router":  # noqa: PLR2004 - older than the rule
            self._hand_messages_to_router(step)
        self.commit()

    def _name_project(self, step: RunStepRow) -> None:
        """A project created without a name gets one from the intent of its first run."""
        if self.project.name is not None or self.state is None:
            return
        words = " ".join(str(self.state["initial_intent"]).split())
        name = words if len(words) <= PROJECT_NAME_LENGTH else words[:PROJECT_NAME_LENGTH].rstrip()
        if not name:
            return
        self.project.name = name
        self.sink.emit(
            "project_named",
            {"step_id": str(step.id), "project_id": str(self.project.id), "name": name},
            step_id=step.id,
        )

    def _hand_messages_to_router(self, step: RunStepRow) -> None:
        """The messages that wait are delivered to the intent router in this step."""
        waiting = self._pending_messages()
        for message in waiting:
            message.delivery = MessageDelivery.DELIVERED
            message.delivered_in_step_id = step.id
            self.sink.emit(
                "message_delivered",
                {"message_id": str(message.id), "step_id": str(step.id), "node": "intent_router"},
                step_id=step.id,
            )
        if waiting:
            self._for_router(waiting)

    def _on_step_done(self) -> bool:
        """A step ended: record it. Returns True when the walk must stop here."""
        step = self.step
        state = self.state
        if step is None or state is None:
            return False
        failed = str(self.chunk.get("status", "")) == "failed"  # noqa: PLR2004 - older than the rule
        step.status = StepStatus.FAILED if failed else StepStatus.SUCCEEDED
        step.finished_at = utcnow()
        step.usage_json = _dumps(self.step_usage)
        step.llm_calls = self.step_calls
        step.model_id = self.step_model
        step.produced_json = _dumps(self.sink.produced())
        step.state_json = _dumps(state)
        if failed:
            error = dict(self.chunk.get("error") or {})
            step.error = str(error.get("message") or "the step failed")
            self.failure = (_error_code(error.get("code")), step.error)
        self.run.current_stage = str(state.get("current_stage", self.run.current_stage))
        self.run.iteration_count = int(state.get("iteration_count", 0))
        self.run.usage_json = _dumps(self.run_usage)
        self.sink.emit(
            "node_end",
            {
                "node": step.node,
                "step_id": str(step.id),
                "status": step.status,
                "usage": self.step_usage,
            },
            step_id=step.id,
        )
        self._record_checkpoint(step)
        self.step = None
        self.sink.step_id = None
        self.commit()
        return self.paused or failed or self._cancelled()

    def _record_checkpoint(self, step: RunStepRow) -> None:
        """A checkpoint step: store the interrupt it holds, or the one it resolved at once."""
        payload = self.chunk.get("interrupt_payload")
        spec = workflow_definition.nodes().get(step.node, {})
        if payload:
            row = self._interrupt_row(step, payload)
            self.session.add(row)
            self.session.flush()
            self.paused = True
            self.sink.emit(
                "interrupt",
                {
                    "node": step.node,
                    "step_id": str(step.id),
                    "payload": {
                        "interrupt_id": str(row.id),
                        "prompt": row.prompt,
                        "options": payload["options"],
                        "questions": [
                            {"source": "definition", **question}
                            for question in payload["questions"]
                        ],
                        "allow_edits": row.allow_edits,
                        "review_artifacts": payload["review_artifacts"],
                    },
                },
                step_id=step.id,
            )
            return
        for outcome in self.chunk.get("checkpoint_outcomes", []):
            if not outcome.get("automatic") or outcome.get("silent"):
                continue
            row = self._interrupt_row(
                step,
                {
                    "prompt": spec.get("prompt", ""),
                    "options": spec.get("options", []),
                    "questions": spec.get("questions", []),
                    "allow_edits": spec.get("allow_edits", False),
                    "review_artifacts": [],
                },
            )
            row.status = InterruptStatus.RESOLVED
            row.resolved_at = utcnow()
            self.session.add(row)
            self.session.flush()
            self.session.add(
                HumanDecisionRow(
                    id=new_id(),
                    interrupt_id=row.id,
                    run_id=self.run.id,
                    decided_by=None,
                    option=outcome["option"],
                    feedback=None,
                    answers_json=_dumps({}),
                    modified_items_json=_dumps([]),
                )
            )

    def _interrupt_row(self, step: RunStepRow, payload: Mapping[str, Any]) -> InterruptRow:
        return InterruptRow(
            id=new_id(),
            run_id=self.run.id,
            step_id=step.id,
            node=step.node,
            prompt=str(payload.get("prompt", "")),
            options_json=_dumps(payload.get("options", [])),
            questions_json=_dumps(payload.get("questions", [])),
            allow_edits=bool(payload.get("allow_edits", False)),
            artifacts_json=_dumps(payload.get("review_artifacts", [])),
        )

    def commit(self) -> None:  # noqa: D102 - older than the rule
        top = self.session.scalar(
            select(func.max(RunEventRow.sequence)).where(RunEventRow.run_id == self.run.id)
        )
        self.run.last_event_id = int(top or 0)
        self.run.updated_at = utcnow()
        self.session.commit()

    # — the end of a walk —
    def _fail_unexpected(self, exc: Exception) -> None:
        self.run = cast("RunRow", self.session.get(RunRow, self.run_id))
        if self.step is not None:
            step = self.session.get(RunStepRow, self.step.id)
            if step is not None:
                step.status = StepStatus.FAILED
                step.error = str(exc)
                step.finished_at = utcnow()
        self.failure = (ErrorCode.PROVIDER_ERROR, f"run executor: {exc}")

    def _finish(self) -> UUID | None:
        """Close the walk: a pause, a cancel, a failure or a success; the run the pending messages
        of the thread start when this one succeeded."""
        session = self.session
        run = session.get(RunRow, self.run_id)
        if run is None:
            return None
        self.run = run
        session.refresh(run)
        if run.status == RunStatus.CANCELLED:
            self._end_thread()
            session.commit()
            return None
        if self.paused:
            run.status = RunStatus.INTERRUPTED
            self.commit()
            return None
        current = cast("dict[str, Any]", self.state or {})
        final = current.get("status", "succeeded")
        failed = self.failure is not None or final == "failed"  # noqa: PLR2004 - older than the rule
        if failed and self.failure is None:
            error = dict(current.get("error") or {})
            self.failure = (
                _error_code(error.get("code")),
                str(error.get("message") or "the workflow failed"),
            )
        run.status = RunStatus.FAILED if failed else RunStatus.SUCCEEDED
        run.finished_at = utcnow()
        run.usage_json = _dumps(self.run_usage)
        sink = self.sink
        sink.step_id = None
        if failed and self.failure is not None:
            run.error_code, run.error_message = self.failure
            run.error_stage = run.current_stage
            sink.emit(
                "error",
                {"message": run.error_message, "code": run.error_code, "stage": run.error_stage},
            )
        sink.emit("done", {"status": run.status})
        self._end_thread()
        follow_up = self._start_follow_up() if run.status == RunStatus.SUCCEEDED else None
        if run.status == RunStatus.FAILED:
            self._undeliver_pending()
        self.commit()
        return follow_up

    def _end_thread(self) -> None:
        self.thread.current_stage = self.run.current_stage

    def _undeliver_pending(self) -> None:
        for message in self._pending_messages():
            message.delivery = MessageDelivery.UNDELIVERED

    def _start_follow_up(self) -> UUID | None:
        """Messages left pending by a run that succeeded start the next run together.

        A request may have started a run of the thread meanwhile, and the database refuses a second
        unfinished run of the workflow: the messages then wait for that run, as they would have
        if they had come after it. A run that took the number is written again with the next one.
        """
        waiting = self._pending_messages()
        if not waiting:
            return None
        for _attempt in range(service.RUN_NUMBER_ATTEMPTS):
            top = self.session.scalar(
                select(func.max(RunRow.number)).where(RunRow.thread_id == self.thread.id)
            )
            run = RunRow(
                id=new_id(),
                thread_id=self.thread.id,
                project_id=self.project.id,
                number=int(top or 0) + 1,
                started_by=self.run.started_by,
                workflow_name=self.run.workflow_name,
                workflow_version=self.run.workflow_version,
                status=RunStatus.QUEUED,
                current_stage="intent_routing",
                run_config_json=self.run.run_config_json,
                input_json=_dumps(
                    run_config_rules.choices_input(run_config_rules.choices_of(self.run.input_json))
                ),
                usage_json=_dumps(zero_usage()),
            )
            try:
                with self.session.begin_nested():
                    self.session.add(run)
            except IntegrityError:
                existing = self.session.scalar(
                    select(RunRow).where(
                        RunRow.thread_id == self.thread.id,
                        RunRow.workflow_name == self.run.workflow_name,
                        RunRow.status.in_(UNFINISHED_RUN_STATUSES),
                    )
                )
                if existing is not None:
                    for message in waiting:
                        message.run_id = existing.id
                    return None
                continue
            for message in waiting:
                message.delivery = MessageDelivery.STARTED_RUN
                message.run_id = run.id
            return run.id
        return None


def run_job(
    engine: Engine, run_id: UUID, settings: Settings, *, resume_interrupt: UUID | None = None
) -> None:
    """The job of a run: walk it, then walk the run that its pending messages started, and so on."""
    current: UUID | None = run_id
    resume = resume_interrupt
    while current is not None:
        # Every line logged while the run walks carries its id.
        with structlog.contextvars.bound_contextvars(run_id=str(current)):
            current = RunWalker(engine, current, settings).execute(resume)
        resume = None


def recover_runs(engine: Engine) -> list[UUID]:
    """What the API does when it starts again: a run that was `running` lost the step in
    progress and fails with `server_restarted`; a run that was `queued` is returned to be started;
    a run that was `interrupted` waits as before."""
    queued: list[UUID] = []
    with make_sync_session_factory(engine)() as session:
        for run in session.scalars(
            select(RunRow).where(RunRow.status.in_((RunStatus.QUEUED, RunStatus.RUNNING)))
        ).all():
            if run.status == RunStatus.QUEUED:
                queued.append(run.id)
                continue
            run.status = RunStatus.FAILED
            run.error_code = ErrorCode.SERVER_RESTARTED
            run.error_message = "The server restarted while the run was working."
            run.error_stage = run.current_stage
            run.finished_at = utcnow()
            for step in session.scalars(
                select(RunStepRow).where(
                    RunStepRow.run_id == run.id,
                    RunStepRow.status == StepStatus.RUNNING,
                )
            ).all():
                step.status = StepStatus.FAILED
                step.error = run.error_message
                step.finished_at = utcnow()
                # The walk commits before each call to the model, so the lost step may have left
                # part of its writes; the project goes back to how it was before the step.
                restore.bring_back(
                    session, run.project_id, step, Origin.of_agent(run_id=run.id, step_id=step.id)
                )
            sink = SqlArtifactSink(engine, run_id=run.id)
            sink.bind(session)
            sink.emit(
                "error",
                {"message": run.error_message, "code": run.error_code, "stage": run.error_stage},
            )
            run.last_event_id = sink.emit("done", {"status": RunStatus.FAILED})
        session.commit()
    return queued
