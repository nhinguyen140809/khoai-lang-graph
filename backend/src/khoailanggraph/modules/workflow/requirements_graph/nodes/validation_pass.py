"""One pass of the validator, whichever way its model works: what the pass found, the checks of the
specification that the code makes itself, the review of its verdict by the decision layer, and
what the verdict changes in the run."""

from collections.abc import Sequence
from dataclasses import dataclass

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.artifacts.domain.content.items import SpecRequirementContent
from khoailanggraph.modules.artifacts.domain.content.items.analyzed_requirement import (
    RequirementType,
)
from khoailanggraph.modules.workflow.application.ports import ArtifactRef, ItemRecord
from khoailanggraph.modules.workflow.application.run_context import RunContext, WorkflowVersion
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
    DecisionSpec,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.gate_decisions import (
    run_decision,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    kinds,
    node_ids,
    stage_names,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    run_definition_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import writers_of
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import live_items
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    directive_sink,
    log_decision,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node
from khoailanggraph.modules.workflow.requirements_graph.step.state import REState, REStateUpdate
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import ReadingStep
from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
from khoailanggraph.shared.kernel.directive_source import DirectiveSource
from khoailanggraph.shared.kernel.run_status import RunStatus


@dataclass(frozen=True)
class FoundIssue:
    """What a validation issue says, as the review of the verdict and the rework read it."""

    title: str
    category: str
    severity: str
    description: str


@dataclass(frozen=True)
class ValidationPass:
    """One pass of the validator: its number, the verdict of its model, the issues it found, and
    how many requirements and backlog items it checked."""

    iteration: int
    verdict: ValidationVerdict
    issues: Sequence[FoundIssue]
    requirement_count: int
    backlog_count: int


def report_title(iteration: int) -> str:
    """The title of the report of a validation pass."""
    return f"Verification report, iteration {iteration}"


def untestable_requirements(spec_items: Sequence[ItemRecord]) -> dict[str, str]:
    """What keeps each requirement that cannot be tested from being tested, by key, read off the
    items instead of trusted to an eye.

    A requirement without an acceptance criterion, and a quality requirement without a number to
    check it against, always fail a test; the validator's model usually says so, but a model that
    misses one lets an untestable requirement into the law."""
    untestable: dict[str, str] = {}
    for item in spec_items:
        requirement = content_of(item, SpecRequirementContent)
        criteria = [line.strip() for line in requirement.acceptance_criteria if line.strip()]
        fit = (requirement.fit_criterion or "").strip()
        missing: list[str] = []
        if not criteria:
            missing.append("no acceptance criterion")
        if requirement.type is RequirementType.NON_FUNCTIONAL and not fit:
            missing.append("no fit criterion with a number to check it against")
        if missing:
            untestable[str(item["key"])] = " and ".join(missing)
    return untestable


def analysis_items(step: ReadingStep) -> list[ItemRecord]:
    """The current items of the analysis of the project; none before the first analysis."""
    record = step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    return [] if record is None else live_items(step.entries, record)


def issues_summary(count: int) -> str:
    """The summary of a validation report: how many issues it holds."""
    return f"{count} issue(s)"


def reviewed_verdict(context: RunContext, validation: ValidationPass) -> ValidationVerdict:
    """The verdict of the pass after the decision layer of the run reviewed it.

    Gate point 3/3 (validation_status_review): the decision layer of the run, when on, reviews the
    validator's verdict; a high-confidence override can pass or fail the run, a low-confidence one
    keeps the verdict of the model, a very low one flags human review."""
    decision_settings = context.element(DecisionSettings)
    status_spec = DecisionSpec(
        name="validation_passes",
        kind="noul",
        criteria=(
            "taken together, the artifacts satisfy all nine validation dimensions "
            "(completeness, consistency, ambiguity, correctness, feasibility, "
            "testability, traceability, stakeholder coverage, conflicts); true passes"
        ),
        default=(validation.verdict is ValidationVerdict.PASS),
    )
    human_spec = DecisionSpec(
        name="needs_human_attention",
        kind="noul",
        criteria=(
            "the validation verdict is close, contested or consequential enough "
            "that a human reviewer should look at it before it is accepted"
        ),
        default=False,
    )
    decision_result = run_decision(
        decision_settings,
        context.model_clients,
        "validation_status_review",
        {
            "llm_verdict": validation.verdict,
            "llm_issues": [
                {
                    "category": issue.category,
                    "severity": issue.severity,
                    "description": issue.description,
                }
                for issue in validation.issues
            ],
            "requirement_count": validation.requirement_count,
            "backlog_count": validation.backlog_count,
            "iteration_count": validation.iteration,
        },
        [status_spec, human_spec],
        providers=context.element(DecisionProviders),
    )
    if decision_result is None:
        return validation.verdict
    final_status = validation.verdict
    policy = confidence_policy(decision_settings)
    status_applied = apply_confidence_policy(decision_result, status_spec, final_status, policy)
    human_applied = apply_confidence_policy(decision_result, human_spec, False, policy)  # noqa: FBT003 - older than the rule
    verdict = decision_result.value("validation_passes")
    if status_applied.is_applied and verdict is not None:
        final_status = ValidationVerdict.PASS if verdict else ValidationVerdict.FAIL
    bits = [f"llm={validation.verdict}", f"final={final_status}"]
    if human_applied.needs_human:
        bits.append("flagged for human attention")
    log_decision(
        node_ids.VALIDATOR,
        "validation_status_review",
        decision_result,
        [status_applied, human_applied],
        f"{decision_result.provider} reviewed the validation verdict ({', '.join(bits)})",
    )
    return final_status


def verdict_updates(
    state: REState,
    context: RunContext,
    verdict: tuple[ArtifactRef, int, ValidationVerdict],
    issues: Sequence[FoundIssue],
) -> REStateUpdate:
    """What the pass changes in the state: its report and its verdict, the end of the run when
    the documents pass, else the issues for the steps that write them again."""
    report, iteration, final_status = verdict
    updates: REStateUpdate = {
        "validation_report": report,
        "iteration_count": iteration,
        "response_validator_status": final_status,
    }
    if final_status is ValidationVerdict.PASS:
        updates["status"] = RunStatus.SUCCEEDED
        updates["current_stage"] = stage_names.DONE
    elif _goes_back_to_the_writer(state, updates, context.element(WorkflowVersion).number):
        updates["rework_directives"] = _validation_directives(context, iteration, issues)
    return updates


def _goes_back_to_the_writer(state: REState, updates: REStateUpdate, workflow_version: int) -> bool:
    """The edges of the definition send the run back to the requirement engineer after this
    check; a check that the limit of that edge stops leaves no directive that nobody would read."""
    after: REState = {**state, **updates, "trail": [*state.get("trail", []), node_ids.VALIDATOR]}
    return next_node(node_ids.VALIDATOR, after, workflow_version) == node_ids.REQUIREMENT_ENGINEER


# The documents that a failed validation sends back to be written again.
REWRITTEN_AFTER_VALIDATION = (kinds.REQUIREMENT_SPECIFICATION, kinds.PRODUCT_BACKLOG)


def _validation_directives(
    context: RunContext, iteration: int, issues: Sequence[FoundIssue]
) -> list[str]:
    """What a failed validation found, for each step that writes again what it checked: without
    it the step is asked to write its document again with no word about what failed."""
    found = "\n".join(
        f"- [{issue.category}] {issue.title}: {issue.description}" for issue in issues
    )
    return [
        directive_sink(context).create_directive(
            context.run_id,
            DirectiveKind.REWORK,
            target_node=node,
            source=DirectiveSource.VALIDATION,
            iteration=iteration,
            instruction=found,
            items=[],
        )
        for node in writers_of(REWRITTEN_AFTER_VALIDATION, run_definition_of(context))
    ]
