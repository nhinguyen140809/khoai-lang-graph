"""The workflow state of the requirements engineering graph (the state_schema of version 2).

The state keeps *references*, not copies: every artifact appears at the
version the step used, as an ArtifactRef; the content lives in the artifact
store, and a version is never rewritten, so any saved checkpoint stays
readable. The state lists no items: a step reads them from the project.
Pending messages are NOT part of the state (runtime.md: the executor hands
them to the intent router through the config). The runtime
channels the executor and the conditional edges share beyond the 16 schema
fields: `first_run` (the entry routing §2.1), the analyst's and the
validator's verdicts of the latest pass, the resolved checkpoint outcomes and
the run's routed target, so the edges stay pure functions of the state.
"""

from __future__ import annotations

import operator
from enum import StrEnum
from typing import TYPE_CHECKING, Annotated, NotRequired, TypedDict

from pydantic import TypeAdapter

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (  # noqa: TC001 - LangGraph reads the annotations of the state at run time
    ValidationVerdict,
)
from khoailanggraph.modules.workflow.application.ports import ArtifactRef  # noqa: TC001 - LangGraph reads the annotations of the state at run time
from khoailanggraph.modules.workflow.requirements_graph.definition import stage_names
from khoailanggraph.modules.workflow.requirements_graph.step.review_shapes import (  # noqa: TC001 - LangGraph reads the annotations of the state at run time
    AskedQuestion,
    ReviewOption,
)
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.kernel.stage_name import StageName  # noqa: TC001 - LangGraph reads the annotations of the state at run time
from khoailanggraph.shared.kernel.workflow_kinds import (  # noqa: TC001 - LangGraph reads the annotations of the state at run time
    ItemKind,
)
from khoailanggraph.shared.types.annotation_classes import enum_classes_in
from khoailanggraph.shared.types.errors import ErrorCode  # noqa: TC001 - LangGraph reads the annotations of the state at run time

if TYPE_CHECKING:
    from collections.abc import Mapping


class ItemRef(TypedDict):  # noqa: D101 - older than the rule
    item_id: str
    kind: ItemKind
    key: str
    version: int


class InterruptPayload(TypedDict):
    """What a checkpoint asks the user when the run pauses there: the prompt, the options, the
    questions, and the documents under review."""

    node: NodeId
    prompt: str
    options: list[ReviewOption]
    questions: list[AskedQuestion]
    review_artifacts: list[ArtifactRef]


class RunError(TypedDict):  # noqa: D101 - older than the rule
    code: ErrorCode
    message: str
    stage: StageName


class AnalystVerdict(StrEnum):
    """Whether the analysis can go to its review, or needs more interviews first."""

    OK = "ok"
    NEEDS_INTERVIEWS = "needs_interviews"


class ReviewBrief(TypedDict, total=False):
    """What a checkpoint reads when it pauses the run, left by the node before it. Each key is
    there only when that node wrote it."""

    # The words of the review that the node suggests, as it wrote them.
    prompt: str
    options: list[dict[str, object]]
    # The questions that the checkpoint puts to the user, as the agent wrote them.
    questions: list[dict[str, object]]
    # The message that the intent router asks about, and the same message with the answers.
    message: str
    answered_message: str


class CheckpointOutcome(TypedDict):
    """Which option (and feedback) a checkpoint resolved with, in this run."""

    node: NodeId
    option: str
    feedback: str
    # True when the checkpoint was not in `review_checkpoints` and took its default option.
    automatic: bool
    # True when nothing was asked, so that the record of the run shows no answer.
    silent: NotRequired[bool]
    # The words that the user wrote at the review, without the answers to the questions of the
    # agent, which the ledger of decisions keeps; absent in an outcome recorded before it.
    user_words: NotRequired[str]


class REState(TypedDict):
    """The 16 schema fields of `state_schema`, plus the runtime channels."""

    # — run inputs, set before the graph runs and never rewritten —
    project_id: str
    initial_intent: str
    run_config: dict[str, object]
    first_run: bool

    # Artifact references, at the version the run produced them. The items of an artifact are read
    # from the project when a step runs: a list of them kept here would be old after an edit.
    elicitation_plan: ArtifactRef | None
    research_corpus: ArtifactRef | None
    interview_transcripts: list[ArtifactRef]
    validation_report: ArtifactRef | None

    # — human review and rework, as ids the features layer records —
    human_feedback: Annotated[list[str], operator.add]
    rework_directives: Annotated[list[str], operator.add]
    checkpoint_outcomes: Annotated[list[CheckpointOutcome], operator.add]
    # The nodes that ran in this run, in the order they ran: how many times an edge was taken is
    # counted here.
    trail: Annotated[list[NodeId], operator.add]

    # — routing channels the conditional edges read (single-run scope) —
    # The verdict of the latest analyst pass, None before the first; a conflict that no one
    # resolved needs more interviews, which the control node reworks.
    response_analyst_status: AnalystVerdict | None
    # The verdict of the latest validator pass, None before the first.
    response_validator_status: ValidationVerdict | None
    # Where the intent router routed this round (one of the steps a message may go to).
    routed_target: NodeId

    # — runtime channels of the executor, not part of the workflow state it shows —
    # The node that a walk begins at (a resume or a retry) instead of the entry rule.
    start_at: NodeId
    # The review a checkpoint hands to the executor when it pauses the run.
    interrupt_payload: InterruptPayload | None
    # What the node before each checkpoint wrote for its review, by the id of the checkpoint.
    review_briefs: dict[NodeId, ReviewBrief]
    # How many steps the state has gone through: the key of the next step in its run, the same
    # each time the walk runs that step again from this state. Absent in a state kept before it.
    step_seq: NotRequired[int]

    # — run bookkeeping —
    # The keys of the personas heard in this round of interviews.
    heard_personas: list[str]
    interview_turn: int
    interviewer_stop: bool
    iteration_count: int
    current_stage: StageName
    status: RunStatus
    error: RunError | None


class REStateUpdate(TypedDict, total=False):
    """What a node gives back: some fields of the state, each with the type it has there. The
    graph adds the lists with a reducer to the state and replaces the other fields. The project,
    the intent and the settings of the run are not here: no node rewrites them."""

    first_run: bool
    elicitation_plan: ArtifactRef | None
    research_corpus: ArtifactRef | None
    interview_transcripts: list[ArtifactRef]
    validation_report: ArtifactRef | None
    human_feedback: list[str]
    rework_directives: list[str]
    checkpoint_outcomes: list[CheckpointOutcome]
    trail: list[NodeId]
    response_analyst_status: AnalystVerdict | None
    response_validator_status: ValidationVerdict | None
    routed_target: NodeId
    start_at: NodeId
    interrupt_payload: InterruptPayload | None
    review_briefs: dict[NodeId, ReviewBrief]
    step_seq: int
    heard_personas: list[str]
    interview_turn: int
    interviewer_stop: bool
    iteration_count: int
    current_stage: StageName
    status: RunStatus
    error: RunError | None


def checked_state(fields: object) -> REState:
    """A state read back from JSON or put together from parts, with the enums and the shapes of
    its fields again; fields that do not make a state raise the validation error."""
    if isinstance(fields, dict):
        # A state stored before the trail was kept has none yet.
        fields = {"trail": [], **fields}
    return _STATE.validate_python(fields)


def read_state_update(fields: object) -> REStateUpdate:
    """Fields of the state built outside a node, checked against the state as an update is."""
    return _STATE_UPDATE.validate_python(fields)


def make_initial_state(
    project_id: str,
    initial_intent: str,
    run_config: Mapping[str, object],
    *,
    first_run: bool,
) -> REState:
    """The state a first graph invocation receives; every key is present."""
    return REState(
        project_id=project_id,
        initial_intent=initial_intent,
        run_config=dict(run_config),
        first_run=first_run,
        elicitation_plan=None,
        research_corpus=None,
        interview_transcripts=[],
        validation_report=None,
        human_feedback=[],
        rework_directives=[],
        checkpoint_outcomes=[],
        trail=[],
        response_analyst_status=None,
        response_validator_status=None,
        routed_target=NodeId(""),
        start_at=NodeId(""),
        interrupt_payload=None,
        review_briefs={},
        heard_personas=[],
        interview_turn=0,
        interviewer_stop=False,
        iteration_count=0,
        current_stage=stage_names.INTENT_ROUTING,
        status=RunStatus.RUNNING,
        error=None,
    )


_STATE = TypeAdapter(REState)
_STATE_UPDATE = TypeAdapter(REStateUpdate)
# The enum classes that the state holds, which a store of the state must rebuild as they were.
STATE_ENUMS = enum_classes_in(REState)
