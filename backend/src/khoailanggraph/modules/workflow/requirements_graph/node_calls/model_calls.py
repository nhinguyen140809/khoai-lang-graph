"""The one way a node asks a model: the prompt of its role filled by its context recipe, and a
checked answer; with the small helpers that every node shares around the call."""

from collections.abc import Mapping, Sequence
from typing import Protocol, runtime_checkable

import structlog
from pydantic import BaseModel

from khoailanggraph.modules.workflow.application.ports import (
    DirectiveSink,
    UserDecisions,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext, WorkflowVersion
from khoailanggraph.modules.workflow.application.step_agents import StructuredOutputAgent
from khoailanggraph.modules.workflow.prompts import prompt_registry as prompt_loader
from khoailanggraph.modules.workflow.requirements_graph.context.context_recipes import (
    recipe_of,
)
from khoailanggraph.modules.workflow.requirements_graph.context.section_overflows import (
    section_limits,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_model import (
    DecisionResult,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_policy import (
    AppliedDecision,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
    WorkflowDefinition,
    definition_of_run,
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    AgentNoteOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
)
from khoailanggraph.shared.agents.chat_messages import ChatMessage
from khoailanggraph.shared.agents.closed_fields import ClosedField
from khoailanggraph.shared.agents.context import ContextBuilder, SectionText, Stability
from khoailanggraph.shared.agents.model_client import ModelClient
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.step_recap import AgentNote

logger = structlog.get_logger(__name__)


def log_decision(
    node: NodeId,
    decision_id: str,
    result: DecisionResult,
    applied: list[AppliedDecision],
    extra: str,
) -> None:
    """One structured log line per gate decision — the observability of the
    decision layer: provider, per-spec action, fallback, latency."""
    logger.info(
        "decision",
        node=node,
        decision_id=decision_id,
        provider=result.provider,
        fallback_used=result.fallback_used,
        latency_ms=round(result.latency_ms, 1),
        applied=[item.model_dump(mode="json") for item in applied],
        summary=extra,
    )


class ReportedOutput(Protocol):
    """An output that tells the user its notes and its report."""

    @property
    def report(self) -> str:
        """What the step did, for the chat."""
        ...

    def first_notes(self, limit: int) -> list[dict[str, str]]:
        """The first `limit` notes, in the order written."""
        ...


@runtime_checkable
class NotesForLaterSteps(Protocol):
    """An output whose agent leaves notes for the later steps."""

    agent_notes: list[AgentNoteOutput]


def tell_user(context: RunContext, step: ReadingStep, output: ReportedOutput) -> None:
    """What the node tells the user: its notes while it worked, then its report as a message.
    The notes that the agent left for the later steps are kept with the step."""
    step.add_notes(output.first_notes(context.element(AgentSettings).max_notes_per_answer))
    step.add_report(output.report)
    if isinstance(output, NotesForLaterSteps):
        step.agent_notes.extend(AgentNote(note.kind, note.text) for note in output.agent_notes)


def directive_sink(context: RunContext) -> DirectiveSink:
    """Where the node writes its directives; every run that walks a node has one."""
    if context.directive_sink is None:
        msg = "the run has no directive sink"
        raise RuntimeError(msg)
    return context.directive_sink


def user_decisions(context: RunContext) -> UserDecisions:
    """How the node asks the user; every run that walks a checkpoint that asks has it."""
    if context.user_decisions is None:
        msg = "the run cannot ask the user"
        raise RuntimeError(msg)
    return context.user_decisions


def invoke[T: BaseModel](
    role: AgentRole,
    context: RunContext,
    schema: type[T],
    prompt_values: Mapping[str, SectionText],
    closed_fields: Sequence[ClosedField],
) -> T:
    """Ask the model of the role in this run for a checked answer; its calls count for the run, and
    its prompt is the one that the definition of the run names."""
    definition = definition_of_run(context.element(WorkflowVersion).number)
    return ask_model(
        role, context.client_of(role), schema, prompt_values, closed_fields, definition=definition
    )


def ask_model[T: BaseModel](  # noqa: PLR0913 - the definition is a keyword of the one call
    role: AgentRole,
    client: ModelClient,
    schema: type[T],
    prompt_values: Mapping[str, SectionText],
    closed_fields: Sequence[ClosedField],
    *,
    definition: WorkflowDefinition | None = None,
) -> T:
    """Write what the role reads by its recipe into the version of its prompt that the definition
    names, and ask the client for a checked answer. The limits of the questions come from the
    definition, so that the prompt, the output model and the check say the same numbers.
    `definition` is the one of the run; a call outside a run reads the latest."""
    messages = prompt_messages(role, client, prompt_values, definition or latest_definition())
    return StructuredOutputAgent(client, schema, closed_fields).hand_in(messages)


def prompt_messages(
    role: AgentRole,
    client: ModelClient,
    prompt_values: Mapping[str, SectionText],
    definition: WorkflowDefinition,
) -> list[ChatMessage]:
    """The messages of the prompt of the role in `definition`, with what the role reads by the
    recipe of the way it runs, each section within the budget that the definition gives it, and
    the limits of the questions of the definition."""
    entry = definition.roles.agent_roles().get(role)
    if entry is None:
        msg = f"role '{role}' has no agent_roles entry in the workflow definition"
        raise ValueError(msg)
    prompt = prompt_loader.load_cached(GRAPH_PACKAGE, role, int(entry["prompt_version"]))
    recipe = recipe_of(role, definition.roles.execution_of(role).mode)
    rules = {
        key: str(value)
        for key, value in definition.graph.question_rules().items()
        if key in recipe.sections
    }
    limits = section_limits(definition.roles.material_of(role))
    sections = recipe.limited(limits).sections_of({**rules, **prompt_values})
    built = ContextBuilder(client.token_estimator).build(sections, role)
    built.check_order(prompt.system + prompt.user)
    return prompt_loader.assemble_prompt(prompt, built.texts, built.last_section_of(Stability.SLOW))
