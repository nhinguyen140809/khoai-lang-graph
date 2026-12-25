"""The one way a node asks a model: the prompt of its role filled by its context recipe, and a
checked answer; with the small helpers that every node shares around the call."""

from collections.abc import Mapping, Sequence
from typing import Any

import structlog
from pydantic import BaseModel

from khoailanggraph.domain.run_config import RunConfig
from khoailanggraph.modules.workflow import prompts as prompt_loader
from khoailanggraph.modules.workflow.application.ports import (
    DirectiveSink,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.domain.node_id import NodeId
from khoailanggraph.modules.workflow.requirements_engineering.context_recipes import (
    RoleName,
    recipe_of,
)
from khoailanggraph.modules.workflow.requirements_engineering.decisions import (
    AppliedDecision,
    DecisionResult,
)
from khoailanggraph.modules.workflow.requirements_engineering.definition import latest_definition
from khoailanggraph.modules.workflow.requirements_engineering.step import (
    ReadingStep,
)
from khoailanggraph.shared.agents.closed_fields import ClosedField
from khoailanggraph.shared.agents.context import ContextBuilder
from khoailanggraph.shared.agents.model_client import ModelClient
from khoailanggraph.shared.types.agent_role import AgentRole

PROMPTS_PACKAGE = "khoailanggraph.modules.workflow.requirements_engineering"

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


def tell_user(context: RunContext, step: ReadingStep, output: Any) -> None:  # noqa: ANN401 - older than the rule
    """What the node tells the user: its notes while it worked, then its report as a message."""
    step.add_notes(output.first_notes(context.limits.max_notes_per_answer))
    step.add_report(output.report)


def directive_sink(context: RunContext) -> DirectiveSink:
    """Where the node writes its directives; every run that walks a node has one."""
    if context.directive_sink is None:
        msg = "the run has no directive sink"
        raise RuntimeError(msg)
    return context.directive_sink


def language_name(run_config: RunConfig) -> str:
    """The name of the language that the run writes its documents in."""
    return "English" if run_config.output_language == "en" else "Vietnamese"  # noqa: PLR2004 - older than the rule


def invoke[T: BaseModel](
    role: AgentRole,
    context: RunContext,
    schema: type[T],
    prompt_values: Mapping[str, str],
    closed_fields: Sequence[ClosedField],
) -> T:
    """Ask the model of the role in this run for a checked answer; its calls count for the run."""
    return ask_model(role, context.client_of(role), schema, prompt_values, closed_fields)


def ask_model[T: BaseModel](
    role: AgentRole,
    client: ModelClient,
    schema: type[T],
    prompt_values: Mapping[str, str],
    closed_fields: Sequence[ClosedField],
) -> T:
    """Write what the role reads by its recipe into the version of its prompt that the definition
    names, and ask the client for a checked answer. The limits of the questions come from the
    definition, so that the prompt, the output model and the check say the same numbers."""
    entry = latest_definition().roles.agent_roles().get(role)
    if entry is None:
        msg = f"role '{role}' has no agent_roles entry in the workflow definition"
        raise ValueError(msg)
    prompt = prompt_loader.load_cached(PROMPTS_PACKAGE, role, int(entry["prompt_version"]))
    recipe = recipe_of(RoleName(role))
    rules = {
        key: str(value)
        for key, value in latest_definition().graph.question_rules().items()
        if key in recipe.sections
    }
    sections = recipe.sections_of({**rules, **prompt_values})
    built = ContextBuilder(client.token_estimator).build(sections, role)
    built.check_order(prompt.system + prompt.user)
    messages = prompt_loader.assemble_prompt(prompt, built.texts)
    return client.structured(messages, schema, closed_fields)
