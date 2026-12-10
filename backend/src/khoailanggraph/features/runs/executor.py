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
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast
from uuid import UUID, uuid4

from langgraph.graph import END
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session  # noqa: TC002 - runtime type of the session factory

from khoailanggraph.agents.requirements_engineering import definition as workflow_definition
from khoailanggraph.agents.requirements_engineering import (
    points,
    review,
    rounds,
    routing,
    scale,
    validation,
)
from khoailanggraph.agents.requirements_engineering.graph import build_re_graph
from khoailanggraph.agents.requirements_engineering.nodes import (
    decisions_to_keep,
    live_items,
    spec_snapshot,
)
from khoailanggraph.agents.requirements_engineering.ports import RunLimitError
from khoailanggraph.agents.requirements_engineering.state import (
    CheckpointOutcome,
    REState,
    make_initial_state,
)
from khoailanggraph.domain.run_config import DEFAULT_MAX_STEPS
from khoailanggraph.features.artifacts.models import ArtifactRow
from khoailanggraph.features.artifacts.service import SqlArtifactSink
from khoailanggraph.features.documents.service import sync_latest_texts
from khoailanggraph.features.me.models import UserRow, UserSettingsRow
from khoailanggraph.features.projects.models import ProjectRow
from khoailanggraph.features.runs import config as run_config_rules
from khoailanggraph.features.runs import restore, service
from khoailanggraph.features.runs import usage as run_usage_totals
from khoailanggraph.features.runs.config import parameter_defaults
from khoailanggraph.features.runs.models import (
    UNFINISHED_RUN_STATUSES,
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
from khoailanggraph.platform.db import make_sync_session_factory
from khoailanggraph.platform.origin import Origin
from khoailanggraph.settings import get_settings

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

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


def _now() -> datetime:
    return datetime.now(UTC)


def _dumps(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, default=str).encode("utf-8")


# The steps a rework takes beside its interviews: the stages that work again, their questions,
# checks and reviews.
REWORK_STEPS = 14
# The bound of the graph runtime, far above any step limit.
GRAPH_RECURSION_LIMIT = 10_000
# The checkpoints whose answers send a step back to work.
ASKS_THAT_REWORK = frozenset({"ask_personas", "ask_analysis", "ask_spec", "ask_message"})
# The options of a review that send work back.
OPTIONS_THAT_REWORK = frozenset({"reject_reanalyse", "reject_reinterview", "not_ok", "other"})


def _loads(blob: bytes | None) -> Any:
    return json.loads((blob or b"null").decode("utf-8"))


def _asks_for_work(questions: list[dict[str, Any]], answers: Mapping[str, Any]) -> bool:
    """Whether the user gave an answer the step that asked has to act on.

    Whatever they picked for a question of the agent, the default included, is what they ask for:
    an agent may offer as its default something it has not done. A question left out takes the
    default without asking anything. The numbers of the research are the server's, and their
    default is what stands, so only other numbers or typed words count there."""
    for question in questions:
        key = str(question.get("key"))
        answer = answers.get(key)
        if answer is None or not points.is_answered(answer):
            continue
        if key != scale.QUESTION_KEY:
            return True
        default = question.get("default_answer") or {}
        if answer.get("text") or sorted(answer.get("choice_keys") or []) != sorted(
            default.get("choice_keys") or []
        ):
            return True
    return False


def _keep_what_the_answers_settle(
    state: REState, node: str, questions: list[dict[str, Any]], answers: Mapping[str, Any]
) -> list[str]:
    """The issues of the analysis that these answers settle. A question left alone is answered
    with its default. A choice settles its issue at once; words of the user that no choice says
    are kept with the issue, which closes when the step that reads them carries them out. Returns
    the issues the user left to the interviewees, which stay open and are asked of them."""
    spec = workflow_definition.nodes().get(node, {})
    brief = state.get("review_briefs", {}).get(str(spec.get("asks_before") or node), {})
    issues = {
        str(entry["key"]): str(entry["issue"])
        for entry in [*(brief.get("questions") or []), *questions]
        if entry.get("issue")
    }
    settled = dict(state.get("settled_issues") or {})
    typed = dict(state.get("typed_points") or {})
    to_interviews: list[str] = []
    for question in questions:
        key = str(question["key"])
        if key not in issues:
            continue
        issue = issues[key]
        given = answers.get(key)
        answer = given or question.get("default_answer") or {}
        chosen = answer.get("choice_keys") or []
        if review.INTERVIEWEES_KEY in chosen:
            to_interviews.append(issue)
            settled.pop(issue, None)
            typed.pop(issue, None)
            continue
        if not chosen or review.OTHER_KEY in chosen:
            # The line as the step reads it, with where the point is.
            line = review.describe_answers([question], {key: answer}).partition("\n")[2]
            if given and line:
                typed[issue] = " ".join(line.removeprefix("- ").split())
            continue
        # The resolution holds the words of the answer, without where the point is.
        plain = {name: value for name, value in question.items() if name != "about"}
        words = review.describe_answers([plain], {key: answer}).partition("\n")[2]
        if words:
            settled[issue] = words.removeprefix("- ")
            typed.pop(issue, None)
    state["settled_issues"] = settled
    state["typed_points"] = typed
    return to_interviews


def _read_as_words(
    questions: list[dict[str, Any]], answers: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """The questions whose answers the agents read as words. The numbers of the research are
    applied by the server and ask no step to do anything; what the user typed about them is read
    too, since it may say more than the numbers."""
    typed = bool((answers.get(scale.QUESTION_KEY) or {}).get("text"))
    return [entry for entry in questions if typed or entry.get("key") != scale.QUESTION_KEY]


def _keep_the_points(
    outcome: CheckpointOutcome,
    questions: list[dict[str, Any]],
    answers: Mapping[str, Any],
    typed: str,
) -> None:
    """Which open points the user asked to have changed, which answers ask for nothing, what they
    typed, and, after the last check, the step that fixes the changes: the backlog manager when
    every one is about the backlog, else the requirement engineer. `typed` is the feedback the
    user wrote."""
    written = [
        str(answer.get("text") or "").strip()
        for answer in answers.values()
        if isinstance(answer, dict)
    ]
    if words := [text for text in (typed.strip(), *written) if text]:
        outcome["typed"] = words
    # What they ask that no open point is about is a request of its own, which the checks verify.
    own = [
        line
        for question in questions
        if question.get("key") == points.OTHER_CHANGES_KEY
        and points.is_answered(answers.get(points.OTHER_CHANGES_KEY))
        for line in review.describe_answers([question], answers).splitlines()[1:]
    ]
    if own:
        outcome["own"] = own
    answered = [question["about"] for question in points.changes(questions, answers)]
    if answered:
        outcome["points"] = [str(about["key"]) for about in answered]
    no_change = [
        line
        for question in points.kept(questions, answers)
        for line in review.describe_answers([question], answers).splitlines()[1:]
    ]
    if no_change:
        outcome["no_change"] = no_change
    spec = workflow_definition.nodes().get(str(outcome["node"]), {})
    if "revises" not in spec:
        return
    general = points.is_answered(answers.get(points.OTHER_CHANGES_KEY)) or bool(
        typed.strip() and not answered
    )
    if not answered and not general:
        outcome["revise"] = ""
    elif not general and all(
        str(about.get("category")) in validation.BACKLOG_CATEGORIES for about in answered
    ):
        outcome["revise"] = "backlog_manager"
    else:
        outcome["revise"] = "requirement_engineer"


def _keep_the_recheck(
    state: REState, questions: list[dict[str, Any]], answers: Mapping[str, Any]
) -> list[dict[str, Any]]:
    """Whether the user asked for the whole specification to be checked again; the server applies
    it, so the question is left out of what the agents read. Returns the other questions."""
    for entry in questions:
        if entry.get("key") == points.RECHECK_KEY:
            answer = answers.get(points.RECHECK_KEY) or {}
            state["full_recheck"] = points.RECHECK_YES in (answer.get("choice_keys") or [])
            state["recheck_offered"] = True
    return [entry for entry in questions if entry.get("key") != points.RECHECK_KEY]


def _keep_the_scale(
    state: REState, questions: list[dict[str, Any]], answers: Mapping[str, Any]
) -> None:
    """The number of interviewees and documents that the user confirmed at this review."""
    for entry in questions:
        if entry.get("key") == scale.QUESTION_KEY:
            state["research_scale"] = scale.chosen(entry, answers.get(scale.QUESTION_KEY))


class RunExecutor:
    """Where the jobs of the runs execute: on a thread of the process, or inline."""

    def __init__(self, mode: str) -> None:
        self.inline = mode == "inline"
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

    def create_directive(
        self,
        run_id: str,
        kind: str,
        *,
        target_node: str,
        iteration: int,
        instruction: str,
        items: list[DirectiveItem],
        said: Sequence[str] = (),
        ask: Sequence[str] = (),
    ) -> str:
        row = DirectiveRow(
            id=uuid4(),
            run_id=UUID(run_id),
            kind=kind,
            issued_by_step_id=self.step_id(),
            target_node=target_node,
            iteration=iteration,
            instruction=instruction,
            items_json=_dumps(items),
            details_json=_dumps(
                {
                    **({"said": list(said)} if said else {}),
                    **({"ask": list(ask)} if ask else {}),
                }
            ),
        )
        self.session.add(row)
        self.session.flush()
        return str(row.id)

    def read_directive(self, directive_id: str) -> Any:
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
            "said": [str(text) for text in (_loads(row.details_json) or {}).get("said", [])],
            "ask": [str(key) for key in (_loads(row.details_json) or {}).get("ask", [])],
        }


class UsageGate:
    """Around every call to a model: the limits before it, the usage after it."""

    def __init__(self, walker: RunWalker) -> None:
        self.walker = walker
        # Reads the notes of the answer that the model writes now; each call starts a new one.
        self.notes = NoteStream()

    def before_call(self, role: str) -> None:
        self.notes = NoteStream()
        walker = self.walker
        limit_seconds = get_settings().node_timeout_seconds
        if walker.step is not None and time.monotonic() - walker.step_started > limit_seconds:
            msg = f"The step took longer than {limit_seconds:g} seconds."
            raise RunLimitError("timeout", msg)
        # What the node wrote so far is saved before the wait for the model, so the stream shows
        # it and no write lock is held while the model works.
        walker.commit()
        spent = walker.run_usage["cost_usd"]
        limit = walker.config.get("max_cost_usd")
        if limit is not None and spent >= float(limit):
            msg = f"The run reached its cost limit of {limit} US dollars."
            raise RunLimitError("cost_limit_exceeded", msg)
        budget = walker.month_budget
        if budget is not None and walker.month_before + spent >= budget:
            msg = f"The monthly budget of {budget} US dollars is spent."
            raise RunLimitError("budget_exceeded", msg)

    def record_text(self, role: str, text: str) -> None:
        self.walker.buffer_text(text)
        # A note is sent as soon as the model has written it, not when the whole answer is done.
        for note in self.notes.feed(text):
            self.walker.stream_note(note)

    def record_call(self, role: str, model_id: str, usage: Usage) -> None:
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
    failure: tuple[str, str] | None = None
    pending_for_router: list[dict[str, str]] = field(default_factory=list)
    # The step that was about to run when messages sent the walk to the intent router.
    preempted: str = ""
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
            if run is None or run.status not in {"queued", "running"}:
                return None
            self.run = run
            self.thread = cast("ThreadRow", session.get(ThreadRow, run.thread_id))
            self.project = cast("ProjectRow", session.get(ProjectRow, run.project_id))
            self.config = _loads(run.run_config_json)
            self.run_usage = run_usage_totals.usage_of(run.usage_json)
            self._load_budget()
            self.sink = SqlArtifactSink(self.engine, run_id=run.id, thread_id=self.thread.id)
            self.sink.bind(session)
            run.status = "running"
            run.started_at = run.started_at or _now()
            try:
                state = self._entry(resume_interrupt)
                self.commit()
                self._walk(state)
            except Exception as exc:
                session.rollback()
                self._fail_unexpected(exc)
            return self._finish()

    def _load_budget(self) -> None:
        user = self.session.get(UserRow, self.run.started_by)
        settings = get_settings()
        budget = user.monthly_budget_usd if user is not None else None
        self.month_budget = budget if budget is not None else settings.default_monthly_budget_usd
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

    def _started_state(self) -> REState:
        starting = self.session.scalar(
            select(MessageRow)
            .where(MessageRow.run_id == self.run.id, MessageRow.author == "user")
            .order_by(MessageRow.sequence)
            .limit(1)
        )
        first_message = (
            self.session.get(MessageRow, self.project.initial_message_id)
            if self.project.initial_message_id
            else starting
        )
        intent = first_message.content if first_message is not None else ""
        first_run = starting is not None and self.project.initial_message_id == starting.id
        state = make_initial_state(str(self.project.id), intent, self.config, first_run=first_run)
        # Every run begins at the intent router, which reads the message the run starts with: the
        # first message is the idea itself, and a later one says what to do next.
        if starting is not None:
            started_by = self.session.scalars(
                select(MessageRow)
                .where(
                    MessageRow.run_id == self.run.id,
                    MessageRow.author == "user",
                    MessageRow.delivery == "started_run",
                )
                .order_by(MessageRow.sequence)
            ).all()
            # Messages left by the run before start this one together: the router reads them all.
            self.pending_for_router = [
                {"id": str(message.id), "content": message.content}
                for message in started_by or [starting]
            ]
        if not first_run:
            self._carry_what_the_user_decided(state)
            cast("dict[str, Any]", state).update(self._project_refs())
            state["current_stage"] = self.run.current_stage
            state["start_at"] = "intent_router"
        self._let_the_settings_stand(state)
        return state

    def _carry_what_the_user_decided(self, state: REState) -> None:
        """What the user decided in the earlier runs of the project, read from the latest state
        that one of them saved: a new run starts from the documents, and what the user said about
        them and the size they confirmed for the research still hold."""
        saved = self.session.scalar(
            select(RunStepRow.state_json)
            .join(RunRow, RunRow.id == RunStepRow.run_id)
            .where(
                RunRow.project_id == self.project.id,
                RunRow.id != self.run.id,
                RunStepRow.state_json.is_not(None),
            )
            .order_by(RunRow.created_at.desc(), RunStepRow.sequence.desc())
            .limit(1)
        )
        if saved is None:
            return
        before = _loads(saved)
        typed: list[str] = []
        for key in before.get("rework_directives", []):
            row = self.session.get(DirectiveRow, UUID(key))
            if row is not None and row.kind == "intent":
                typed.extend((_loads(row.details_json) or {}).get("said", []))
        state["earlier_decisions"] = decisions_to_keep(before, typed)
        state["research_scale"] = dict(before.get("research_scale") or {})

    def _let_the_settings_stand(self, state: REState) -> None:
        """Numbers the user set for this run replace what they confirmed at a question before."""
        state["scale_in_settings"] = self._scale_is_set()
        if state["scale_in_settings"]:
            state["research_scale"] = {}

    def _scale_is_set(self) -> bool:
        """Whether the user set the number of interviewees or documents themselves: in the
        settings of the project or their own, or by a number of this run that is not the default
        of the definition."""
        names = set(scale.PARAMETERS.values())
        saved = [self.project.run_config_json]
        settings_row = self.session.get(UserSettingsRow, self.run.started_by)
        if settings_row is not None:
            saved.append(settings_row.default_run_config_json)
        if any(
            names & set((_loads(blob or b"{}") or {}).get("parameters") or {}) for blob in saved
        ):
            return True
        used = dict(self.config.get("parameters") or {})
        defaults = parameter_defaults()
        return any(name in used and used[name] != defaults.get(name) for name in names)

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
                ArtifactRow.kind == "interview_transcript",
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

    def _resumed_state(self, interrupt_id: UUID) -> REState:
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
        self._apply_decision(state, interrupt, decision)
        return state

    def _decide_again(self, state: REState, step: RunStepRow) -> None:
        """A retry that starts right after a checkpoint the user decided keeps that decision: the
        state saved at the checkpoint was written before the answer came."""
        interrupt = self.session.scalar(select(InterruptRow).where(InterruptRow.step_id == step.id))
        if interrupt is None:
            return
        decision = self.session.scalar(
            select(HumanDecisionRow).where(HumanDecisionRow.interrupt_id == interrupt.id)
        )
        # A default the run took by itself is already in the state the step saved.
        if decision is not None and decision.decided_by is not None:
            self._apply_decision(state, interrupt, decision, replay=True)

    def _apply_decision(
        self,
        state: REState,
        interrupt: InterruptRow,
        decision: HumanDecisionRow,
        *,
        replay: bool = False,
    ) -> None:
        """Put what the user decided at a checkpoint into the state, and name the step that the
        walk goes on at. With `replay`, a retry applies a decision again: what it wrote the first
        time (the message of the user, the redo instruction) is used as it is."""
        option = str(decision.option or "")
        given = dict(_loads(decision.answers_json) or {})
        asked = _keep_the_recheck(state, _loads(interrupt.questions_json) or [], given)
        given.pop(points.RECHECK_KEY, None)
        decided = review.describe_answers(_read_as_words(asked, given), given)
        _keep_the_scale(state, asked, given)
        to_interviews = _keep_what_the_answers_settle(state, interrupt.node, asked, given)
        feedback = "\n\n".join(part for part in (decision.feedback or "", decided) if part)
        state["checkpoint_outcomes"] = [
            *state["checkpoint_outcomes"],
            {
                "node": interrupt.node,
                "option": option,
                "feedback": feedback,
                "automatic": False,
                "changed": _asks_for_work(asked, given),
            },
        ]
        if to_interviews:
            state["checkpoint_outcomes"][-1]["to_interviews"] = to_interviews
        _keep_the_points(
            state["checkpoint_outcomes"][-1], asked, given, str(decision.feedback or "")
        )
        if feedback:
            state["human_feedback"] = [*state["human_feedback"], feedback]
        questions = {str(q.get("key")): q for q in _loads(interrupt.questions_json or b"[]")}
        clarifications = []
        for key, answer in given.items():
            if not isinstance(answer, dict) or (
                key == scale.QUESTION_KEY and not answer.get("text")
            ):
                continue
            # In words, not in the keys of the choices: what the user picked becomes part of
            # the idea, which the analyst quotes and the code checks the quote against.
            question = questions.get(str(key), {})
            if text := review.own_words(question, answer):
                clarifications.append(f"- {question.get('prompt', key)}: {text}")
        state["status"] = "running"
        state["interrupt_payload"] = None
        chosen: dict[str, Any] = next(
            (entry for entry in _loads(interrupt.options_json) if entry["key"] == option), {}
        )
        self.sink.user_id = decision.decided_by
        self._apply_the_points(
            state,
            interrupt.node,
            asked,
            given,
            approved=bool(chosen.get("approves")),
            typed=str(decision.feedback or ""),
        )
        if chosen.get("approves"):
            for ref in _loads(interrupt.artifacts_json) or []:
                self.sink.approve_artifact(str(ref["artifact_id"]))
        target = routing.next_after_checkpoint(interrupt.node, state)
        if target == END:
            # The user asked for nothing more: the documents are delivered as they are.
            state["status"] = "succeeded"
            state["current_stage"] = "done"
        self._settle_asked_idea(interrupt.node, target, state, clarifications)
        if option == routing.OTHER_OPTION:
            # Something else: the words of the user are a message of the thread, which goes to the
            # intent router, and the router writes the directive for the step that does the work.
            if not replay:
                # With what they said about the open points, which is part of their words.
                self._say_something_else(feedback)
        elif option and not chosen.get("approves"):
            written = (
                self.session.scalar(
                    select(DirectiveRow.id).where(DirectiveRow.human_decision_id == decision.id)
                )
                if replay
                else None
            )
            if written is not None:
                state["rework_directives"] = [*state["rework_directives"], str(written)]
                state["start_at"] = target
                self.run.current_stage = str(state["current_stage"])
                return
            directive = DirectiveRow(
                id=uuid4(),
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

    def _apply_the_points(
        self,
        state: REState,
        node: str,
        questions: list[dict[str, Any]],
        answers: Mapping[str, Any],
        *,
        approved: bool,
        typed: str,
    ) -> None:
        """Do what the answers about open points say of the documents themselves: close the points
        of the check the user says are none or accepts, confirm the assumptions they keep, mark
        wrong the ones they correct, aim the next repair at the points they chose, remember the
        points they left, which no repair takes by itself, and judge the report again by what is
        still open."""
        kept = points.kept(questions, answers)
        report = state.get("validation_report")
        for question in kept:
            about = question["about"]
            if points.kind_of(about) != points.CHECK or not report:
                continue
            self._mark_item(str(report["artifact_id"]), str(about["key"]), "status", "dismissed")
            key = str(about["key"])
            state["dismissed_points"] = {
                **(state.get("dismissed_points") or {}),
                key: points.held(about),
            }
            self._drop_the_requests(state, key)
        analysis = self.sink.read_artifact(state["project_id"], "requirements_analysis")
        for question in [*kept, *points.changes(questions, answers)]:
            about = question["about"]
            if points.kind_of(about) != points.ASSUMPTION or analysis is None:
                continue
            status = "confirmed" if question in kept else "invalidated"
            self._mark_item(
                str(analysis["artifact_id"]), str(about["key"]), "validation_status", status
            )
        general = bool(typed.strip()) or points.is_answered(answers.get(points.OTHER_CHANGES_KEY))
        state["left_points"] = points.left_after(
            state.get("left_points") or {},
            questions,
            answers,
            approved=approved,
            general=general,
        )
        chosen = [
            str(question["about"]["key"])
            for question in points.changes(questions, answers)
            if points.kind_of(question["about"]) == points.CHECK
        ]
        if chosen and not approved:
            state["targeted_points"] = chosen
            self._keep_what_was_asked(state, questions, answers)
        if node == "checkpoint_spec" and approved:
            self._accept_what_is_open(state)
        if kept or (node == "checkpoint_spec" and approved):
            self._judge_again(state)

    def _keep_what_was_asked(
        self, state: REState, questions: list[dict[str, Any]], answers: Mapping[str, Any]
    ) -> None:
        """Count, for each point of the check, how often the user asked for it to be changed,
        and keep the value they typed for it with what its items held then."""
        asked = dict(state.get("answered_points") or {})
        awaited = dict(state.get("awaited_values") or {})
        texts: dict[str, str] | None = None
        for question in points.changes(questions, answers):
            about = question["about"]
            if points.kind_of(about) != points.CHECK:
                continue
            key = str(about["key"])
            asked[key] = int(asked.get(key, 0)) + 1
            typed = points.typed_value(question, answers.get(str(question["key"])))
            numbers = sorted(rounds.numbers_in(typed))
            if not numbers:
                awaited.pop(key, None)
                continue
            if texts is None:
                texts = {
                    str(item["key"]): rounds.words_of(item["content"])
                    for kind in ("requirement_specification", "product_backlog")
                    if (record := self.sink.read_artifact(state["project_id"], kind)) is not None
                    for item in live_items(self.sink, record)
                }
            awaited[key] = {
                "numbers": numbers,
                "had": {
                    str(item): sorted(rounds.numbers_in(texts[str(item)]))
                    for item in about.get("items") or []
                    if str(item) in texts
                },
            }
        state["answered_points"], state["awaited_values"] = asked, awaited

    def _drop_the_requests(self, state: REState, key: str) -> None:
        """The requests that a closed point stood for are settled: the user took them back."""
        standing = dict(state.get("request_points") or {})
        if key not in standing:
            return
        handled = dict(state.get("handled_requests") or {})
        for request in standing.pop(key):
            handled[request] = {"action": "declined", "note": "You closed the point."}
        state["request_points"], state["handled_requests"] = standing, handled

    def _accept_what_is_open(self, state: REState) -> None:
        """An approval of the specification accepts what its check left open, all but the points
        of high severity, which the check of the finished documents asks about. A specification
        approved in a run saved before the checks kept what they read counts as checked."""
        record = self.sink.read_artifact(state["project_id"], "requirement_specification")
        if record is not None and not state.get("checked_spec"):
            state["checked_spec"] = spec_snapshot(record, live_items(self.sink, record))
        report = state.get("validation_report")
        if not report or str(report.get("title")) != validation.SPEC_CHECK_TITLE:
            return
        accepted = dict(state.get("accepted_points") or {})
        for item in self.sink.read_items(str(report["artifact_id"])):
            content = item["content"]
            if content.get("status") == "open" and content.get("severity") != "high":
                accepted[str(item["key"])] = {
                    "title": str(content.get("title")),
                    "items": [
                        str(target)
                        for link in item["links"]
                        if link["link_type"] == "flags"
                        for target in link["targets"]
                    ],
                }
        state["accepted_points"] = accepted

    def _judge_again(self, state: REState) -> None:
        """A report passes when no open point of it blocks: closing or accepting the last one
        makes it pass, without another check."""
        report = state.get("validation_report")
        if not report:
            return
        remarks = state.get("remarks")
        accepted = state.get("accepted_points") or {}
        for item in self.sink.read_items(str(report["artifact_id"])):
            key, content = str(item["key"]), item["content"]
            if content.get("status") != "open" or key in accepted:
                continue
            if remarks is None and content.get("severity") != "low":
                return
            if remarks is not None and key not in remarks:
                return
        row = self.session.get(ArtifactRow, UUID(str(report["artifact_id"])))
        if row is None:
            return
        if json.loads(row.content_json).get("status") != "pass":
            state["validation_report"] = self.sink.update_artifact_content(
                str(report["artifact_id"]), {"status": "pass"}
            )
        state["response_validator_status"] = "pass"

    def _mark_item(self, artifact_id: str, key: str, field: str, value: str) -> None:
        for item in self.sink.read_items(artifact_id):
            if str(item["key"]) == key and item["content"].get(field) != value:
                self.sink.update_item_content(
                    str(item["item_id"]),
                    {**item["content"], field: value},
                    reason="reviewed",
                    by_user=True,
                )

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
        if spec.get("purpose") != "ask" or "asks_before" in spec or "revises" in spec:
            return
        text = "\n\nClarifications from the user:\n" + "\n".join(clarifications)
        if target == "intent_router":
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
                author="user",
                content=text,
                delivery="pending",
            ),
        )
        self.thread.last_message_at = _now()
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

    def _keep_later_requests(self, state: REState, original: RunStepRow) -> None:
        """A retry goes back in the documents, not in what the user asked: the instructions of the
        messages delivered after the step it starts from stay with the run. The retried step reads
        its own messages again, when it is the one that reads them."""
        first = original.sequence + (1 if original.node == "intent_router" else 0)
        # The message that opens a project is the idea itself, never an instruction.
        if state.get("first_run"):
            first = max(first, 2)
        later = self.session.scalars(
            select(DirectiveRow.id)
            .join(RunStepRow, RunStepRow.id == DirectiveRow.issued_by_step_id)
            .where(
                DirectiveRow.kind == "intent",
                RunStepRow.run_id == original.run_id,
                RunStepRow.sequence >= first,
            )
            .order_by(RunStepRow.sequence)
        ).all()
        kept = list(state.get("rework_directives", []))
        state["rework_directives"] = [*kept, *(str(key) for key in later if str(key) not in kept)]

    def _retried_state(self, from_step_id: UUID) -> REState:
        """The state saved before a step of another run, to walk from that step again."""
        original = self.session.get(RunStepRow, from_step_id)
        if original is None:
            msg = "the step to retry from does not exist"
            raise ValueError(msg)
        previous = self._step_before(original)
        if previous is None or previous.state_json is None:
            starting = self.session.scalar(
                select(MessageRow)
                .where(MessageRow.run_id == original.run_id, MessageRow.author == "user")
                .order_by(MessageRow.sequence)
                .limit(1)
            )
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
        else:
            state = cast("REState", _loads(previous.state_json))
            state["status"] = "running"
            state["error"] = None
            state["interrupt_payload"] = None
            state["run_config"] = self.config
            self._decide_again(state, previous)
        self._let_the_settings_stand(state)
        state["start_at"] = original.node
        self._keep_later_requests(state, original)
        if original.node == "intent_router":
            self.pending_for_router = self._messages_of_router_step(original)
        restore.bring_back(
            self.session,
            self.project.id,
            original,
            Origin(actor="user", user_id=self.run.started_by, run_id=self.run.id),
        )
        return state

    # — the walk —
    def _walk(self, state: REState) -> None:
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
                if mode == "tasks":
                    task = cast("dict[str, Any]", payload)
                    if "input" in task:
                        verdict = self._on_task_start(str(task["name"]))
                        if verdict == "stop":
                            return
                        if verdict == "router":
                            self.preempted = str(task["name"])
                            restart = True
                            break
                elif mode == "updates":
                    for node, chunk in cast("dict[str, Any]", payload).items():
                        if node not in {"__interrupt__", "__end__"}:
                            self.chunk.update(chunk or {})
                else:
                    self.state = cast("REState", payload)
                    if self.step is not None and self._on_step_done():
                        return
            if not restart:
                return
            state = cast("REState", dict(self.state or state))
            state["start_at"] = "intent_router"

    def _step_limit(self) -> int:
        """The step limit of the run: `max_steps`, and the steps of everything the user asked for
        beyond one pass over the work. The limit guards against a loop that runs by itself; it
        does not cut short work the user sent back, which would take their request and then fail
        on it. The cost limit and the budget keep what a run spends in bounds."""
        base = int(self.config.get("max_steps", DEFAULT_MAX_STEPS))
        parameters = dict(self.config.get("parameters") or {})
        target = int(parameters.get("target_personas_num", 3))
        per_interview = 2 * int(parameters.get("max_turns", 6)) + 2
        state = cast("dict[str, Any]", self.state or {})
        personas = len(state.get("personas", []))
        interviews = personas * per_interview
        extra = max(0, personas - target) * per_interview
        for outcome in state.get("checkpoint_outcomes", []):
            if outcome.get("automatic"):
                continue
            node, option = str(outcome.get("node")), str(outcome.get("option") or "")
            if option == "reject_reinterview" or outcome.get("to_interviews"):
                extra += interviews + REWORK_STEPS
            elif option in OPTIONS_THAT_REWORK or (
                node in ASKS_THAT_REWORK and outcome.get("feedback")
            ):
                extra += REWORK_STEPS
        return base + extra + self._messages_midway() * (interviews + REWORK_STEPS)

    def _messages_midway(self) -> int:
        """How many messages of the user reached this run after its first step."""
        count = self.session.scalar(
            select(func.count())
            .select_from(MessageRow)
            .join(RunStepRow, RunStepRow.id == MessageRow.delivered_in_step_id)
            .where(RunStepRow.run_id == self.run.id, RunStepRow.sequence > 1)
        )
        return int(count or 0)

    def _graph_config(self) -> dict[str, Any]:
        engine = self.engine
        return {
            # The walker enforces the step limit itself; the runtime's own bound only has to stay
            # above it, also when the limit grows with what the user asks for during the walk.
            "recursion_limit": GRAPH_RECURSION_LIMIT,
            "configurable": {
                "run_id": str(self.run.id),
                "artifact_sink": self.sink,
                "directive_sink": DirectiveSink(
                    self.session, lambda: self.step.id if self.step is not None else None
                ),
                "llm_gate": UsageGate(self),
                "models": self.config.get("models", {}),
                "pending_messages": self.pending_for_router,
                "next_step": lambda: self.preempted,
                # How many steps the run may still take: a loop that cannot finish another round
                # within them ends with what it has, instead of failing at the limit.
                "steps_left": lambda: self._step_limit() - int(self.run.step_count),
                "message_history": self._message_history(),
                "research_search": self.tool(
                    "research_search",
                    service.make_research_search(get_settings()),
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
            who = "user" if row.author == "user" else f"agent ({row.agent_role or 'workflow'})"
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

        def run(*args: Any) -> Any:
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
            limit = get_settings().tool_timeout_seconds
            try:
                return future.result(timeout=limit)
            except FutureTimeout:
                msg = f"The tool {name} took longer than {limit:g} seconds."
                raise RunLimitError("timeout", msg) from None
            finally:
                pool.shutdown(wait=False)

        return run

    def _cancelled(self) -> bool:
        self.session.refresh(self.run, attribute_names=["status"])
        return self.run.status == "cancelled"

    def _validation_status(self, state: dict[str, Any]) -> str | None:
        """The verdict of the last validation report this run wrote, or None when it wrote none:
        a run succeeds when its walk ends, also with a document that did not pass."""
        ref = state.get("validation_report")
        if not ref:
            return None
        row = self.session.get(ArtifactRow, UUID(str(ref["artifact_id"])))
        if row is None or row.created_run_id != self.run.id:
            return None
        if row.title == validation.SPEC_CHECK_TITLE:
            # The check before the review judged no backlog: the run has no verdict.
            return None
        status = json.loads(row.content_json).get("status")
        return str(status) if status in {"pass", "fail"} else None

    def _pending_messages(self) -> list[MessageRow]:
        return list(
            self.session.scalars(
                select(MessageRow)
                .where(
                    MessageRow.thread_id == self.thread.id,
                    MessageRow.author == "user",
                    MessageRow.delivery == "pending",
                )
                .order_by(MessageRow.sequence)
            ).all()
        )

    def _on_task_start(self, node: str) -> str:
        """A node is about to run: the safe point before it, then its step. Returns `stop`, `router`
        (the pending messages go to the intent router first) or an empty string."""
        if self._cancelled():
            return "stop"
        if node != "intent_router" and self._pending_messages():
            return "router"
        limit = self._step_limit()
        if self.run.step_count >= limit:
            self._stop_before(
                node, "step_limit_exceeded", f"The run reached its limit of {limit} steps."
            )
            return "stop"
        self._begin_step(node)
        return ""

    def _stop_before(self, node: str, code: str, message: str) -> None:
        """Fail the run before `node`, and keep that as a failed step: the run can be tried again
        from it, with everything the steps before it wrote."""
        self._begin_step(node)
        step = cast("RunStepRow", self.step)
        step.status = "failed"
        step.error = message
        step.finished_at = _now()
        self.failure = (code, message)
        self.sink.emit(
            "node_end",
            {"node": node, "step_id": str(step.id), "status": "failed", "usage": zero_usage()},
            step_id=step.id,
        )
        self.step = None
        self.sink.step_id = None
        self.commit()

    def _begin_step(self, node: str) -> None:
        spec = workflow_definition.nodes().get(node, {})
        state = self.state
        subject: dict[str, Any] | None = None
        if state is not None and node in {"interviewer", "persona_agent"}:
            personas = state.get("personas", [])
            index = int(state.get("active_persona_index", 0))
            subject = cast("dict[str, Any]", personas[index]) if index < len(personas) else None
        step = RunStepRow(
            id=uuid4(),
            run_id=self.run.id,
            sequence=self.run.step_count + 1,
            node=node,
            agent_role=spec.get("agent_role"),
            stage=str(spec.get("stage") or self.run.current_stage),
            status="running",
            iteration=int(state["iteration_count"]) if state is not None else 0,
            subject_item_id=UUID(str(subject["item_id"])) if subject else None,
            started_at=_now(),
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
        if node == "intent_router":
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

    def _messages_of_router_step(self, step: RunStepRow) -> list[dict[str, str]]:
        """What the intent router read, or was to read, in `step`: the messages delivered to it,
        and when it is the first step of its run the ones that start the run, in the order they
        were sent. The first step of a retry run reads what the step it retried read."""
        read = MessageRow.delivered_in_step_id == step.id
        if step.sequence == 1:
            starts = (MessageRow.run_id == step.run_id) & (MessageRow.delivery == "started_run")
            read = read | starts
        rows = self.session.scalars(
            select(MessageRow)
            .where(MessageRow.thread_id == self.thread.id, MessageRow.author == "user", read)
            .order_by(MessageRow.sequence)
        ).all()
        if not rows and step.sequence == 1:
            run = self.session.get(RunRow, step.run_id)
            retried_from = (_loads(run.input_json) or {}).get("retry_from_step_id") if run else None
            if retried_from:
                retried = self.session.get(RunStepRow, UUID(str(retried_from)))
                if retried is not None:
                    return self._messages_of_router_step(retried)
        return [{"id": str(row.id), "content": row.content} for row in rows]

    def _hand_messages_to_router(self, step: RunStepRow) -> None:
        """The messages that wait are delivered to the intent router in this step. The first step
        of a run reads them together with the ones that start it.

        The step that opens a project reads only the idea, whose directive is not an instruction:
        a message that waits then is routed at the next safe point."""
        state = self.state
        if (
            step.sequence == 1
            and state is not None
            and state.get("first_run")
            and not state.get("routed_target")
        ):
            return
        waiting = self._pending_messages()
        for message in waiting:
            message.delivery = "delivered"
            message.delivered_in_step_id = step.id
            self.sink.emit(
                "message_delivered",
                {"message_id": str(message.id), "step_id": str(step.id), "node": "intent_router"},
                step_id=step.id,
            )
        if waiting:
            starting = list(self.pending_for_router) if step.sequence == 1 else []
            self.pending_for_router[:] = [
                *starting,
                *({"id": str(message.id), "content": message.content} for message in waiting),
            ]

    def _on_step_done(self) -> bool:
        """A step ended: record it. Returns True when the walk must stop here."""
        step = self.step
        state = self.state
        if step is None or state is None:
            return False
        failed = str(self.chunk.get("status", "")) == "failed"
        step.status = "failed" if failed else "succeeded"
        step.finished_at = _now()
        step.usage_json = _dumps(self.step_usage)
        step.llm_calls = self.step_calls
        step.model_id = self.step_model
        step.produced_json = _dumps(self.sink.produced())
        step.state_json = _dumps(state)
        if failed:
            error = dict(self.chunk.get("error") or {})
            step.error = str(error.get("message") or "the step failed")
            self.failure = (str(error.get("code") or "node_failed"), step.error)
            # What the failed step wrote before it stopped is half a document: put the project
            # back to how it was before the step, as a retry of this step would, so no reader
            # takes the half for the analysis. Every version stays in the revisions.
            self.session.flush()
            restore.bring_back(
                self.session,
                self.project.id,
                step,
                Origin.of_agent(agent_role=step.agent_role, run_id=self.run.id),
            )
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
            row.status = "resolved"
            row.resolved_at = _now()
            self.session.add(row)
            self.session.flush()
            self.session.add(
                HumanDecisionRow(
                    id=uuid4(),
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
            id=uuid4(),
            run_id=self.run.id,
            step_id=step.id,
            node=step.node,
            prompt=str(payload.get("prompt", "")),
            options_json=_dumps(payload.get("options", [])),
            questions_json=_dumps(payload.get("questions", [])),
            allow_edits=bool(payload.get("allow_edits", False)),
            artifacts_json=_dumps(payload.get("review_artifacts", [])),
        )

    def commit(self) -> None:
        top = self.session.scalar(
            select(func.max(RunEventRow.sequence)).where(RunEventRow.run_id == self.run.id)
        )
        self.run.last_event_id = int(top or 0)
        self.run.updated_at = _now()
        self.session.commit()

    # — the end of a walk —
    def _fail_unexpected(self, exc: Exception) -> None:
        self.run = cast("RunRow", self.session.get(RunRow, self.run_id))
        if self.step is not None:
            step = self.session.get(RunStepRow, self.step.id)
            if step is not None:
                step.status = "failed"
                step.error = str(exc)
                step.finished_at = _now()
        self.failure = ("provider_error", f"run executor: {exc}")

    def _finish(self) -> UUID | None:
        """Close the walk: a pause, a cancel, a failure or a success; the run the pending messages
        of the thread start when this one succeeded."""
        session = self.session
        run = session.get(RunRow, self.run_id)
        if run is None:
            return None
        self.run = run
        session.refresh(run)
        if run.status == "cancelled":
            self._end_thread()
            session.commit()
            return None
        if self.paused:
            run.status = "interrupted"
            self.commit()
            return None
        current = cast("dict[str, Any]", self.state or {})
        final = current.get("status", "succeeded")
        failed = self.failure is not None or final == "failed"
        if failed and self.failure is None:
            error = dict(current.get("error") or {})
            self.failure = (
                str(error.get("code") or "node_failed"),
                str(error.get("message") or "the workflow failed"),
            )
        run.status = "failed" if failed else "succeeded"
        run.validation_status = self._validation_status(current)
        run.finished_at = _now()
        run.usage_json = _dumps(self.run_usage)
        sink = self.sink
        sink.step_id = None
        if failed and self.failure is not None:
            run.error_code, run.error_message = self.failure
            # The stage the failing node named (its own), not where the state was left before it.
            failed_stage = (current.get("error") or {}).get("stage")
            run.error_stage = str(failed_stage) if failed_stage else run.current_stage
            sink.emit(
                "error",
                {"message": run.error_message, "code": run.error_code, "stage": run.error_stage},
            )
        sink.emit("done", {"status": run.status})
        self._end_thread()
        follow_up = self._start_follow_up() if run.status == "succeeded" else None
        if run.status == "failed":
            self._undeliver_pending()
        self.commit()
        return follow_up

    def _end_thread(self) -> None:
        self.thread.current_stage = self.run.current_stage

    def _undeliver_pending(self) -> None:
        for message in self._pending_messages():
            message.delivery = "undelivered"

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
                id=uuid4(),
                thread_id=self.thread.id,
                project_id=self.project.id,
                number=int(top or 0) + 1,
                started_by=self.run.started_by,
                workflow_name=self.run.workflow_name,
                workflow_version=self.run.workflow_version,
                status="queued",
                current_stage="intent_routing",
                run_config_json=self.run.run_config_json,
                input_json=_dumps(
                    run_config_rules.choices_input(
                        *run_config_rules.choices_of(self.run.input_json)
                    )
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
                message.delivery = "started_run"
                message.run_id = run.id
            return run.id
        return None


def run_job(engine: Engine, run_id: UUID, *, resume_interrupt: UUID | None = None) -> None:
    """The job of a run: walk it, then walk the run that its pending messages started, and so on."""
    next_run = RunWalker(engine, run_id).execute(resume_interrupt)
    while next_run is not None:
        next_run = RunWalker(engine, next_run).execute()


__all__ = ["RunExecutor", "RunWalker", "UsageGate", "run_job"]


def recover_runs(engine: Engine) -> list[UUID]:
    """What the API does when it starts again: a run that was `running` lost the step in
    progress and fails with `server_restarted`; a run that was `queued` is returned to be started;
    a run that was `interrupted` waits as before."""
    queued: list[UUID] = []
    with make_sync_session_factory(engine)() as session:
        for run in session.scalars(
            select(RunRow).where(RunRow.status.in_(("queued", "running")))
        ).all():
            if run.status == "queued":
                queued.append(run.id)
                continue
            run.status = "failed"
            run.error_code = "server_restarted"
            run.error_message = "The server restarted while the run was working."
            run.error_stage = run.current_stage
            run.finished_at = _now()
            for step in session.scalars(
                select(RunStepRow).where(
                    RunStepRow.run_id == run.id, RunStepRow.status == "running"
                )
            ).all():
                step.status = "failed"
                step.error = run.error_message
                step.finished_at = _now()
                # What the lost step wrote before the restart is half a document: the project is
                # put back to how it was before the step, as when a step fails.
                session.flush()
                restore.bring_back(
                    session,
                    run.project_id,
                    step,
                    Origin.of_agent(agent_role=step.agent_role, run_id=run.id),
                )
            sink = SqlArtifactSink(engine, run_id=run.id)
            sink.bind(session)
            sink.emit(
                "error",
                {"message": run.error_message, "code": run.error_code, "stage": run.error_stage},
            )
            run.last_event_id = sink.emit("done", {"status": "failed"})
        session.commit()
    return queued
