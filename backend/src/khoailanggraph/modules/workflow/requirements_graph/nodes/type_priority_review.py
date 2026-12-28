"""The review of the type and the priority of the requirements of a specification by the decision
layer of the run: an answer with high confidence replaces the one of the engineer, one with low
confidence keeps it, and one with very low confidence flags the requirement for review. Without a
decision provider every requirement keeps what the engineer chose."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items.analyzed_requirement import (
    RequirementType,
)
from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import value_meanings
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_policy import (
    apply_confidence_policy,
    confidence_policy,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_providers import (
    DecisionProviders,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_settings import (
    DecisionSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_spec import (
    DecisionOption,
    DecisionSpec,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.gate_decisions import (
    run_decision,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as definition,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.value_lists import (
    PRIORITY_VALUE_LIST,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import log_decision

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.run_context import RunContext

# The decision of the run that reviews the types and the priorities of the requirements.
TYPE_PRIORITY_DECISION = "spec_type_priority_review"

# The field of an analyzed requirement that holds its type.
_TYPE_FIELD = "type"


@dataclass(frozen=True)
class TypeAndPriority:
    """The type and the priority of one requirement."""

    type: RequirementType
    priority: ListedKey


@dataclass(frozen=True)
class RequirementUnderReview:
    """What the decision layer reads of one requirement, and the type and the priority that the
    engineer chose."""

    ref: str
    title: str
    statement: str
    acceptance_criteria: Sequence[str]
    chosen: TypeAndPriority


def reviewed_types_and_priorities(
    context: RunContext,
    requirements: Sequence[RequirementUnderReview],
    scope: str,
    out_of_scope: Sequence[str],
) -> list[TypeAndPriority]:
    """The type and the priority of each requirement after the review, in the order of
    `requirements`."""
    specs = [spec for index in range(len(requirements)) for spec in _specs(index, requirements)]
    settings = context.element(DecisionSettings)
    result = (
        run_decision(
            settings,
            context.model_clients,
            TYPE_PRIORITY_DECISION,
            {
                "requirements": [
                    {
                        "ref": requirement.ref,
                        "title": requirement.title,
                        "statement": requirement.statement,
                        "llm_type": requirement.chosen.type,
                        "llm_priority": requirement.chosen.priority,
                        "acceptance_criteria": list(requirement.acceptance_criteria),
                    }
                    for requirement in requirements
                ],
                "scope": scope,
                "out_of_scope": list(out_of_scope),
            },
            specs,
            providers=context.element(DecisionProviders),
        )
        if specs
        else None
    )
    if result is None:
        return [requirement.chosen for requirement in requirements]
    policy = confidence_policy(settings)
    applied = {
        spec.name: apply_confidence_policy(result, spec, spec.default, policy) for spec in specs
    }
    log_decision(
        node_ids.REQUIREMENT_ENGINEER,
        TYPE_PRIORITY_DECISION,
        result,
        list(applied.values()),
        f"{result.provider} reviewed type/priority of {len(requirements)} requirement(s)",
    )
    priorities = {ListedKey(option["value"]) for option in _priority_options()}
    reviewed: list[TypeAndPriority] = []
    for index, requirement in enumerate(requirements):
        kind, priority = requirement.chosen.type, requirement.chosen.priority
        type_choice = applied.get(_type_name(index))
        if type_choice is not None and type_choice.is_applied:
            kind = next((value for value in RequirementType if value == type_choice.chosen), kind)
        priority_choice = applied.get(_priority_name(index))
        if (
            priority_choice is not None
            and priority_choice.is_applied
            and isinstance(priority_choice.chosen, str)
            and ListedKey(priority_choice.chosen) in priorities
        ):
            priority = ListedKey(priority_choice.chosen)
        reviewed.append(TypeAndPriority(kind, priority))
    return reviewed


def _specs(index: int, requirements: Sequence[RequirementUnderReview]) -> list[DecisionSpec]:
    chosen = requirements[index].chosen
    return [
        DecisionSpec(
            name=_type_name(index), kind="choice", options=_type_options(), default=chosen.type
        ),
        DecisionSpec(
            name=_priority_name(index),
            kind="choice",
            options=_priority_options(),
            default=chosen.priority,
        ),
    ]


def _type_name(index: int) -> str:
    return f"req_{index + 1:03d}_type"


def _priority_name(index: int) -> str:
    return f"req_{index + 1:03d}_priority"


def _type_options() -> list[DecisionOption]:
    """The types of a requirement, as options of the decision that reviews them, with what each
    means as the content schema of an analyzed requirement says it."""
    meanings = value_meanings(kinds.ANALYZED_REQUIREMENT, _TYPE_FIELD)
    return [{"value": kind.value, "what": meanings[kind]} for kind in RequirementType]


def _priority_options() -> list[DecisionOption]:
    """The priorities of the definition, as options of the decision that reviews them."""
    return [
        {"value": entry["key"], "what": entry["description"]}
        for entry in definition.latest_definition().documents.value_lists()[PRIORITY_VALUE_LIST]
    ]
