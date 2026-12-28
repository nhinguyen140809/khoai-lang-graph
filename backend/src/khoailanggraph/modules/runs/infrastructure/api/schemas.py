"""The shapes of the runs, their steps, their review and their directives in the API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, JsonValue

from khoailanggraph.modules.runs.domain.interrupt import InterruptStatus
from khoailanggraph.modules.runs.infrastructure.artifact_refs import ArtifactRef
from khoailanggraph.modules.workflow import CheckpointPurpose, DirectiveItemRole, QuestionSource
from khoailanggraph.shared.http.responses.serialization import IsoDatetime
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
from khoailanggraph.shared.kernel.directive_source import DirectiveSource
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.question_type import QuestionType
from khoailanggraph.shared.kernel.run_status import RunStatus
from khoailanggraph.shared.kernel.stage_name import StageName
from khoailanggraph.shared.kernel.step_recap import AgentNoteKind, StepReason
from khoailanggraph.shared.kernel.step_status import StepStatus
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind
from khoailanggraph.shared.texts.language import Language
from khoailanggraph.shared.types.errors import ErrorCode
from khoailanggraph.shared.types.model_id import ModelId


class Usage(BaseModel):  # noqa: D101 - older than the rule
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int
    cache_write_tokens: int
    cost_usd: float
    duration_ms: int


class RunConfig(BaseModel):  # noqa: D101 - older than the rule
    models: dict[AgentRole, ModelId]
    review_checkpoints: list[str]
    output_language: Language
    max_steps: int
    max_cost_usd: float | None
    parameters: dict[str, JsonValue]


class RunError(BaseModel):  # noqa: D101 - older than the rule
    code: ErrorCode
    message: str
    stage: StageName


class ItemRef(BaseModel):  # noqa: D101 - older than the rule
    item_id: str
    kind: ItemKind
    key: str
    version: int


class StepNote(BaseModel):
    """A short note of a step to the user, in Markdown. A note of kind `tool` tells of one use of
    the tool named in `tool`."""

    kind: Literal["doing", "finding", "thinking", "tool"]
    text: str
    tool: str | None = None
    created_at: IsoDatetime


class RecapItem(BaseModel):
    """An item that a step wrote, by its key and its title when the step wrote it."""

    key: str
    title: str


class AgentNote(BaseModel):
    """A note that the agent of a step wrote for the steps after it: a note, never a fact."""

    kind: AgentNoteKind
    text: str


class StepRecap(BaseModel):
    """What a step that succeeded did: why it ran, in which round, the directives it took in and
    the items it wrote, built from its saved changes, and the notes its agent left for the steps
    after it."""

    reason: StepReason
    iteration: int
    directive_ids: list[str]
    created: list[RecapItem]
    # The items whose lifecycle fields the step changed.
    changed: list[RecapItem]
    superseded: list[RecapItem]
    # The items that the step deleted, which nothing takes the place of.
    deleted: list[RecapItem]
    links_added: int
    agent_notes: list[AgentNote]


class RunStep(BaseModel):  # noqa: D101 - older than the rule
    id: str
    run_id: str
    sequence: int
    node: NodeId
    agent_role: AgentRole | None
    stage: StageName
    status: StepStatus
    iteration: int
    subject_item_id: str | None
    model_id: str | None
    llm_calls: int
    usage: Usage
    produced: list[ItemRef]
    notes: list[StepNote]
    # None for a step that failed, was taken back, or ran before steps kept a recap.
    recap: StepRecap | None
    error: str | None
    started_at: IsoDatetime
    finished_at: IsoDatetime | None


class Run(BaseModel):  # noqa: D101 - older than the rule
    id: str
    thread_id: str
    project_id: str
    number: int
    started_by: str
    workflow_name: str
    workflow_version: int
    status: RunStatus
    current_stage: StageName
    iteration_count: int
    run_config: RunConfig
    retry_of_run_id: str | None
    error: RunError | None
    usage: Usage
    step_count: int
    last_event_id: int
    started_at: IsoDatetime | None
    finished_at: IsoDatetime | None


class QuestionAnswer(BaseModel):
    """The answer to one question: the chosen keys of a select, the text, or the number. A field
    that does not apply is empty, and every field is always present in a response."""

    choice_keys: list[str] = []
    text: str | None = None
    number: float | None = None


def _is_absent(value: object) -> bool:
    """Whether an optional field has no value, so that a response leaves it out instead of giving
    null."""
    return value is None


class InterruptOption(BaseModel):
    """An option that the user picks to resolve an interrupt, with the words that the review of
    this case adds to it."""

    key: str
    label: str
    requires_feedback: bool
    approves: bool
    is_default: bool
    description: str | None = Field(default=None, exclude_if=_is_absent)
    suggested_feedback: str | None = Field(default=None, exclude_if=_is_absent)


class QuestionChoice(BaseModel):
    """A choice of a selection question."""

    key: str
    label: str
    description: str | None = Field(default=None, exclude_if=_is_absent)
    requires_text: bool


class InterruptQuestion(BaseModel):
    """A question that the user answers to resolve an interrupt, and who asks it."""

    key: str
    type: QuestionType
    prompt: str
    required: bool
    choices: list[QuestionChoice]
    min_selected: int | None
    max_selected: int | None
    default_answer: QuestionAnswer | None
    source: QuestionSource


class InterruptDecision(BaseModel):
    """The human decision that resolved an interrupt."""

    option: str | None
    feedback: str | None
    answers: dict[str, QuestionAnswer]
    decided_by: str | None
    decided_at: IsoDatetime


class Interrupt(BaseModel):
    """A pause of a run, with its options and questions and, once resolved, the decision that
    resolved it. A `review` asks the user to look at documents and approve them or ask for changes;
    an `ask` puts questions of the agent to the user, with no document under review."""

    id: str
    run_id: str
    step_id: str | None
    node: NodeId
    purpose: Literal[CheckpointPurpose.REVIEW, CheckpointPurpose.ASK]
    prompt: str
    options: list[InterruptOption]
    questions: list[InterruptQuestion]
    review_artifacts: list[ArtifactRef]
    status: InterruptStatus
    created_at: IsoDatetime
    resolved_at: IsoDatetime | None
    decision: InterruptDecision | None


class DirectiveItem(BaseModel):
    """An item a directive refers to, and what it is to the directive."""

    item: ItemRef
    role: DirectiveItemRole


class Directive(BaseModel):
    """An instruction that one part of the workflow gives to another: to interview some
    personas again, or to act on a message of the user."""

    id: str
    run_id: str
    kind: DirectiveKind
    issued_by_step_id: str | None
    human_decision_id: str | None
    target_node: NodeId
    source: DirectiveSource
    # The step of the target node that received it; none while no step of the node has.
    consumed_by_step_id: str | None
    iteration: int
    instruction: str
    items: list[DirectiveItem]
    details: dict[str, JsonValue]
    created_at: IsoDatetime


class RunState(BaseModel):
    """The values of the workflow state after a step of a run."""

    run_id: str
    step_id: str | None
    workflow_version: int
    values: dict[str, JsonValue]
