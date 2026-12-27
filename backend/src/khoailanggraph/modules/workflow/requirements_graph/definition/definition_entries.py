"""The entries of a workflow definition file, one shape per section.

A definition is read as JSON and checked against the definition schema, so each shape names the
keys of one schema object: a required key of the schema is a key of the shape, an optional one is
`NotRequired`. The annotations are evaluated when the module loads, so that the required and
optional keys of a shape are known at run time. A field whose values form an enum of the code
holds the text of the value; the reader of the section parses it. A test checks that the shapes
and the schema list the same keys.
"""

from typing import Literal, NotRequired, TypedDict

from khoailanggraph.modules.artifacts.domain.kinds.links import LinkTypeRules
from khoailanggraph.modules.artifacts.domain.rules.content_rules import ListedValue
from khoailanggraph.modules.artifacts.domain.rules.placement_rules import ArtifactKindRules
from khoailanggraph.modules.workflow.domain.role_execution import ExecutionMode
from khoailanggraph.modules.workflow.domain.role_material import OverflowKind
from khoailanggraph.modules.workflow.domain.role_memory import RecapScope
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.memory_scope_kind import MemoryScopeKind
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.question_type import QuestionType
from khoailanggraph.shared.kernel.stage_name import StageName
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType

# The kinds of a node of the graph.
type NodeKind = Literal["start", "end", "agent", "checkpoint", "control"]
# How an edge is bounded: `runs` counts the runs of its source node, `uses` the times the edge was
# taken, `node` leaves the end of the loop to the logic of the node, and `user` waits for the user.
type EdgeLimitKind = Literal["runs", "uses", "node", "user"]
# The name of a condition on the state of a run, in the catalog of the workflow.
type ConditionName = str
# The types of a question that a checkpoint puts to the user.


class RoleToolDefinition(TypedDict):
    """A tool of a role, by its name."""

    name: str


class RoleExecutionDefinition(TypedDict):
    """How a step of a role reaches its result; the keys of a tool loop are there only for one."""

    mode: ExecutionMode
    tools: NotRequired[list[RoleToolDefinition]]
    max_turns_parameter: NotRequired[str]
    max_tool_calls_parameter: NotRequired[str]
    result_max_tokens: NotRequired[int]
    clear_above_tokens: NotRequired[int]


class SectionBudgetDefinition(TypedDict):
    """The budget of one section of the prompt of a role, and what to do above it."""

    section: str
    budget_tokens: int
    overflow: OverflowKind


class RoleMaterialDefinition(TypedDict):
    """What a role reads: the budgets of the sections of its prompt that have one."""

    sections: list[SectionBudgetDefinition]


class AgentNoteLimitsDefinition(TypedDict):
    """How many notes the agent of a role leaves for the later steps, and how long each may be."""

    max_notes: int
    max_chars: int


class SummaryRulesDefinition(TypedDict):
    """When the older part of what a role reads is summed up: the newest tokens that are always
    read word for word, how many tokens before them may wait for the summary, and the version of
    the summary prompt."""

    tail_tokens: int
    summarize_after_tokens: int
    summary_prompt_version: int


class RoleMemoryDefinition(TypedDict):
    """What a role remembers of the earlier steps, and what it leaves for the steps after it."""

    recap_scope: NotRequired[RecapScope]
    previous_runs: NotRequired[int]
    agent_notes: NotRequired[AgentNoteLimitsDefinition]
    recap_summary: NotRequired[SummaryRulesDefinition]


class RoleConversationDefinition(TypedDict):
    """The conversation that the steps of a role take turns in, and when its older turns are
    summed up."""

    kind: MemoryScopeKind
    summary: SummaryRulesDefinition


class AgentRoleDefinition(TypedDict):
    """An agent role: its prompt version, the artifact kinds that its steps read and write (any kind
    when the key is missing), and how its steps run (one structured output when it is missing)."""

    key: AgentRole
    label: str
    description: str
    prompt_version: int
    reads: NotRequired[list[ArtifactKind]]
    writes: NotRequired[list[ArtifactKind]]
    execution: NotRequired[RoleExecutionDefinition]
    material: NotRequired[RoleMaterialDefinition]
    memory: NotRequired[RoleMemoryDefinition]
    conversation: NotRequired[RoleConversationDefinition]


class StageDefinition(TypedDict):
    """A stage of the work, its parent stage, and the acts a client shows while it runs."""

    key: StageName
    title: str
    internal: bool
    parent: StageName | None
    acts: NotRequired[list[str]]


class CheckpointOption(TypedDict):
    """An option that the user picks at a review checkpoint."""

    key: str
    label: str
    requires_feedback: bool
    approves: bool
    is_default: bool


class QuestionChoice(TypedDict):
    """A choice of a selection question."""

    key: str
    label: str
    description: NotRequired[str]
    requires_text: bool


class QuestionAnswer(TypedDict):
    """An answer to a question: the keys of the chosen choices, a text or a number."""

    choice_keys: list[str]
    text: str | None
    number: float | None


class CheckpointQuestion(TypedDict):
    """A question that a checkpoint puts to the user."""

    key: str
    type: QuestionType
    prompt: str
    required: bool
    choices: list[QuestionChoice]
    min_selected: int | None
    max_selected: int | None
    default_answer: QuestionAnswer | None


class NodeDefinition(TypedDict):
    """A node of the graph. Every node has an id, a kind and a label; the other keys belong to
    the kinds that have them: `agent_role` to an agent node, the review and the questions to a
    checkpoint node, the stage to every node but the start and the end. `purpose` is a
    `CheckpointPurpose` value."""

    id: NodeId
    kind: NodeKind
    label: str
    stage: NotRequired[StageName]
    agent_role: NotRequired[AgentRole]
    title: NotRequired[str]
    prompt: NotRequired[str]
    review_artifact_kinds: NotRequired[list[ArtifactKind]]
    options: NotRequired[list[CheckpointOption]]
    questions: NotRequired[list[CheckpointQuestion]]
    agent_questions: NotRequired[bool]
    purpose: NotRequired[str]
    asks_before: NotRequired[NodeId]


class EdgeLimit(TypedDict):
    """What bounds a loop that an edge closes, and the run parameter that holds the number."""

    kind: EdgeLimitKind
    parameter: str | None


class EdgeDefinition(TypedDict):
    """An edge of the graph: the checkpoint option that leads along it, the condition on the state
    that also has to hold, and what bounds the loop that it closes."""

    source: NodeId
    target: NodeId
    label: str | None
    conditional: bool
    option: str | None
    condition: NotRequired[ConditionName | None]
    limit: NotRequired[EdgeLimit | None]


class QuestionRules(TypedDict):
    """The limits of the questions that an agent puts to the user."""

    max_questions: int
    min_choices: int
    max_choices: int


class ArtifactKindDefinition(ArtifactKindRules):
    """An artifact kind: the version of its content schema and the stage that produces it, with
    the rules of the kind."""

    kind: ArtifactKind
    schema_version: int
    stage: StageName


class IssueRule(TypedDict):
    """Where an item kind that records a problem says whether the problem is still open, and the
    link types that tie it to what it is about and to who raised it."""

    status_field: str
    open_values: list[str]
    about_link_types: list[LinkType]
    party_link_types: list[LinkType]


class ItemKindDefinition(TypedDict):
    """An item kind: the version of its content schema, and its issue rule when it records a
    problem."""

    kind: ItemKind
    schema_version: int
    issue: IssueRule | None


class LinkTypeDefinition(LinkTypeRules):
    """A link type: its title and who creates it, with the rules of the type."""

    key: LinkType
    title: str
    agent_only: bool


class ValueListDefinition(TypedDict):
    """A named list of the values that a content field may take."""

    key: str
    title: str
    values: list[ListedValue]


class ToolUseLines(TypedDict):
    """The line shown for one use of a tool, and for several that follow one another; `{count}`
    stands for their number."""

    one: str
    other: str


class ToolDefinition(TypedDict):
    """A tool of the agents, how a client shows its uses, and the acts shown while it runs. `icon`
    names one mark of a fixed set."""

    key: str
    title: str
    description: str
    uses: ToolUseLines
    icon: str
    visible: NotRequired[bool]
    acts: NotRequired[list[str]]


class PersonaAspectDefinition(TypedDict):
    """An aspect that every persona is scored on, and what its low and high ends mean."""

    key: str
    title: str
    description: str
    low: str
    high: str


class ExportTemplateDefinition(TypedDict):
    """An export template: the artifact kinds that its document is built from, and its file
    formats."""

    key: str
    title: str
    artifact_kinds: list[ArtifactKind]
    formats: list[str]
    shows_traceability_matrix: NotRequired[bool]
