"""A step whose role works with tools: it reads what it needs with its read tools, writes the items
of its document with their links, several of a kind in one call, and hands in the rest to end its
step once its document holds the kinds of item that the role must write.

`ToolLoopAgent` runs the loop; this module puts it together for one step: the document that the
tools write into, what they may read, and the tools and limits that the definition names for the
role. What differs from one role to another is given as a `RoleLoop`."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from pydantic import BaseModel

from khoailanggraph.modules.workflow.application.step_agents import (
    ToolLoopAgent,
    ToolLoopSettings,
)
from khoailanggraph.modules.workflow.domain.role_execution import ExecutionMode
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import access_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import live_items
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import known_of
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    prompt_messages,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.step.state import ItemRef
from khoailanggraph.modules.workflow.requirements_graph.tools.decision_tools import UserAsks
from khoailanggraph.modules.workflow.requirements_graph.tools.loop_words import (
    STEP_CONTEXT_WORDS,
    STEP_LOOP_WORDS,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.read_tools import ReadScope
from khoailanggraph.modules.workflow.requirements_graph.tools.tool_registry import (
    StepTools,
    tools_of,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import DocumentWrites
from khoailanggraph.shared.agents.loop import LoopLimits
from khoailanggraph.shared.agents.middleware.loop_context import (
    LoopContext,
    LoopContextLimits,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.domain.role_execution import RoleExecution
    from khoailanggraph.modules.workflow.domain.run_config import RunParameters
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import Known
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
        ReadingStep,
        StepContext,
    )
    from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import DraftKind
    from khoailanggraph.shared.agents.context import SectionText
    from khoailanggraph.shared.agents.middleware.narration import NoteSink
    from khoailanggraph.shared.agents.middleware.replay import CallStore
    from khoailanggraph.shared.agents.model_client import ModelClient
    from khoailanggraph.shared.agents.tokens import TokenEstimator
    from khoailanggraph.shared.agents.tools import AgentTool
    from khoailanggraph.shared.kernel.agent_role import AgentRole
    from khoailanggraph.shared.kernel.node_id import NodeId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


# The documents that hold the interviews: the personas, and the transcript of each.
_INTERVIEWS = frozenset({kinds.PERSONA_CATALOG, kinds.INTERVIEW_TRANSCRIPT})


class LoopLimitMissingError(LookupError):
    """A role that works with tools does not name the run parameter of one of its limits."""


@dataclass(frozen=True)
class LoopDocument:
    """The document that a role writes its items into, and what the step creates when the project
    has none yet: its title and its content before any item."""

    kind: ArtifactKind
    title: str
    empty_content: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class RoleLoop[Submission: BaseModel]:
    """What one role brings to the loop: its role and its node, the document it writes, the kinds
    of item it writes, what it hands in to end its step, the kinds of item that its document must
    hold before it may hand in, the other documents whose items its drafts link to by key, and the
    tools that the step builds itself, by name."""

    role: AgentRole
    node: NodeId
    document: LoopDocument
    drafts: tuple[DraftKind, ...]
    submission: type[Submission]
    required_kinds: tuple[ItemKind, ...] = ()
    linked_documents: tuple[ArtifactKind, ...] = ()
    own_tools: Mapping[str, AgentTool] = field(default_factory=dict)


def hand_in_with_tools[Submission: BaseModel](
    context: RunContext,
    step: StepContext,
    definition: WorkflowDefinition,
    role_loop: RoleLoop[Submission],
    sections: Mapping[str, SectionText],
) -> Submission:
    """Run the loop of the role on the prompt that `sections` fill, with the tools and the limits
    of its execution in the definition, and return what it handed in. The items it wrote are among
    the changes of the step."""
    artifact_id = document_id(step, role_loop.document)
    readable = access_of(role_loop.node, definition).reads
    # The personas and the messages of their interviews are the evidence that a draft may cite,
    # for a role that may read them.
    cites_interviews = readable is None or readable >= _INTERVIEWS
    known: Known = known_of(step) if cites_interviews else {}
    for linked_kind in role_loop.linked_documents:
        linked = step.entries.read_artifact(step.project_id, linked_kind)
        for item in live_items(step.entries, linked):
            known[item["key"]] = ItemRef(
                item_id=item["item_id"], kind=item["kind"], key=item["key"], version=item["version"]
            )
    current = live_items(
        step.entries, step.entries.read_artifact(step.project_id, role_loop.document.kind)
    )
    writes = DocumentWrites(
        step,
        artifact_id,
        DraftWriter(step.changes, artifact_id, current, known),
        known,
        definition.documents.link_types(),
    )
    step_tools = StepTools(
        _read_scope(step, definition, readable),
        context.element(AgentSettings),
        writes,
        role_loop.drafts,
        role_loop.submission,
        role_loop.required_kinds,
        asks=_user_asks(context, step, role_loop.node),
        own_tools=role_loop.own_tools,
    )
    return _hand_in(
        context, step, definition, (role_loop.role, step_tools, role_loop.submission), sections
    )


@dataclass(frozen=True)
class AskingLoop[Submission: BaseModel]:
    """A short loop of a role that writes no item: its role, its node and what it hands in."""

    role: AgentRole
    node: NodeId
    submission: type[Submission]


def hand_in_after_asking[Submission: BaseModel](
    context: RunContext,
    step: ReadingStep,
    definition: WorkflowDefinition,
    asking_loop: AskingLoop[Submission],
    sections: Mapping[str, SectionText],
) -> Submission:
    """Run the short loop of a role that writes no item: it reads what it may and what the user
    decided, asks the user when it must, and hands in the whole of its work in one call."""
    step_tools = StepTools(
        _read_scope(step, definition, access_of(asking_loop.node, definition).reads),
        context.element(AgentSettings),
        submission=asking_loop.submission,
        asks=_user_asks(context, step, asking_loop.node),
    )
    parts = (asking_loop.role, step_tools, asking_loop.submission)
    return _hand_in(context, step, definition, parts, sections)


@dataclass(frozen=True)
class LoopRun[Submission: BaseModel]:
    """One run of the loop of a role: its model, its tools, what it hands in, the run parameters
    that hold its limits, the store in which a rerun of the step finds the calls that the loop
    made before (None to call again), and where what the model says while it works goes (None to
    leave it in the conversation)."""

    client: ModelClient
    step_tools: StepTools
    submission: type[Submission]
    parameters: RunParameters
    kept_calls: CallStore | None = None
    notes: NoteSink | None = None


def run_role_loop[Submission: BaseModel](
    role: AgentRole,
    definition: WorkflowDefinition,
    loop_run: LoopRun[Submission],
    sections: Mapping[str, SectionText],
) -> Submission:
    """Run the loop of `role` on the prompt that `sections` fill, with the tools and the limits of
    its execution in the definition, and return what it handed in."""
    execution = definition.roles.execution_of(role)
    client = loop_run.client
    settings = ToolLoopSettings(
        tools_of(execution.tools, loop_run.step_tools),
        loop_limits(execution, loop_run.parameters),
        STEP_LOOP_WORDS,
        loop_context(execution, client.token_estimator),
        loop_run.kept_calls,
        loop_run.notes,
    )
    messages = prompt_messages(role, client, sections, definition)
    return ToolLoopAgent(client, settings, loop_run.submission).hand_in(messages)


def _read_scope(
    step: ReadingStep, definition: WorkflowDefinition, readable: frozenset[ArtifactKind] | None
) -> ReadScope:
    """What the read tools of the step may read: the documents of the node, or all of them."""
    return ReadScope(
        step.entries,
        step.project_id,
        tuple(definition.documents.artifact_kinds() if readable is None else sorted(readable)),
    )


def _hand_in[Submission: BaseModel](
    context: RunContext,
    step: ReadingStep,
    definition: WorkflowDefinition,
    role_loop: tuple[AgentRole, StepTools, type[Submission]],
    sections: Mapping[str, SectionText],
) -> Submission:
    """Run the loop of the role in the step, with the model of the run and the calls that its
    step kept; what the model says while it works becomes notes of the step. The findings that it
    hands in are told by the node, with its report."""
    role, step_tools, submission = role_loop
    loop_run = LoopRun(
        context.client_of(role),
        step_tools,
        submission,
        step.run_config.parameters,
        context.kept_calls,
        notes=step_notes(step),
    )
    return run_role_loop(role, definition, loop_run, sections)


def step_notes(step: ReadingStep) -> NoteSink:
    """The sink that gives the notes of a loop to the step, which sends them at once."""
    return lambda notes: step.add_notes([note.as_json() for note in notes])


def _user_asks(context: RunContext, step: ReadingStep, node: NodeId) -> UserAsks:
    """How the step reads the decisions of the user and asks. The run stops for the user only when
    the node is one of the points where the run stops for the user."""
    return UserAsks(
        context.run_id,
        node,
        node in step.run_config.review_checkpoints,
        context.decision_ledger,
        context.user_decisions,
    )


def works_with_tools(definition: WorkflowDefinition, role: AgentRole) -> bool:
    """Whether the definition runs the role as a loop of tool calls rather than one call."""
    return definition.roles.execution_of(role).mode is ExecutionMode.TOOL_LOOP


def document_id(step: StepContext, document: LoopDocument) -> str:
    """The id of the document of the project, which the step creates when there is none yet, so
    that the tools write their items into it."""
    record = step.entries.read_artifact(step.project_id, document.kind)
    if record is not None:
        return record["artifact_id"]
    created = step.changes.create_artifact(
        step.project_id, document.kind, title=document.title, content=dict(document.empty_content)
    )
    return created["artifact_id"]


def loop_limits(execution: RoleExecution, parameters: RunParameters) -> LoopLimits:
    """The limits of the loop, read from the run parameters that the role names."""
    names = (execution.max_turns_parameter, execution.max_tool_calls_parameter)
    if names[0] is None or names[1] is None:
        raise LoopLimitMissingError(execution)
    return LoopLimits(int(getattr(parameters, names[0])), int(getattr(parameters, names[1])))


def loop_context(execution: RoleExecution, estimator: TokenEstimator) -> LoopContext:
    """The size of the conversation of the loop, as the definition gives it."""
    limits = LoopContextLimits(execution.result_max_tokens, execution.clear_above_tokens)
    return LoopContext(limits, STEP_CONTEXT_WORDS, estimator)
