"""The validator: checks the specification and the backlog, and sends the issues it finds back to
the node that wrote them. How many times it may do that is the limit of the edge that goes back, in
the definition."""

from collections.abc import Sequence

import structlog

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.artifacts.domain.content.issues import IssueSeverity
from khoailanggraph.modules.artifacts.domain.content.items import SpecRequirementContent
from khoailanggraph.modules.artifacts.domain.content.items.analyzed_requirement import (
    RequirementType,
)
from khoailanggraph.modules.artifacts.domain.content.items.validation_issue import (
    ValidationIssueStatus,
)
from khoailanggraph.modules.workflow.application.ports import (
    ItemRecord,
)
from khoailanggraph.modules.workflow.application.run_context import (
    RunContext,
    WorkflowVersion,
)
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.open_issues import (
    is_open_question,
)
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_views,
)
from khoailanggraph.modules.workflow.requirements_graph.decisions.decision_policy import (
    AppliedDecision,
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
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import writers_of
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import (
    Known,
    key_of,
    link_each,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    directive_sink,
    invoke,
    log_decision,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    validation_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import value_lines
from khoailanggraph.modules.workflow.requirements_graph.outputs.validation_outputs import (
    ValidationIssueDraft,
    ValidatorOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.next_node import next_node
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
    safe_node,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
from khoailanggraph.shared.kernel.directive_source import DirectiveSource
from khoailanggraph.shared.kernel.run_status import RunStatus

logger = structlog.get_logger(__name__)


def _fail_on_untestable(draft: ValidatorOutput, spec_items: Sequence[ItemRecord]) -> None:
    """Turn the checks the code can make into issues of this report, and fail it when one fires."""
    unchecked = untestable_issues(spec_items)
    if not unchecked:
        return
    draft.issues = [*draft.issues, *unchecked]
    draft.status = ValidationVerdict.FAIL


def untestable_issues(spec_items: Sequence[ItemRecord]) -> list[ValidationIssueDraft]:
    """The requirements that cannot be tested, read off the items instead of trusted to an eye.

    A requirement without an acceptance criterion, and a quality requirement without a number to
    check it against, always fail a test; the validator's model usually says so, but a model that
    misses one lets an untestable requirement into the law. These are appended to the issues of the
    report, so the rework loop of the run handles them every time and no run fails over a sentence.
    """
    issues: list[ValidationIssueDraft] = []
    for index, item in enumerate(spec_items, start=1):
        requirement = content_of(item, SpecRequirementContent)
        criteria = [line.strip() for line in requirement.acceptance_criteria if line.strip()]
        fit = (requirement.fit_criterion or "").strip()
        missing: list[str] = []
        if not criteria:
            missing.append("no acceptance criterion")
        if requirement.type is RequirementType.NON_FUNCTIONAL and not fit:
            missing.append("no fit criterion with a number to check it against")
        if not missing:
            continue
        key = str(item["key"])
        issues.append(
            ValidationIssueDraft(
                ref=f"check{index:03d}",
                title=f"{key} cannot be tested",
                category="specification",
                severity=IssueSeverity.HIGH,
                description=f"{key} '{requirement.title}' has {' and '.join(missing)}.",
                suggestion=(
                    "Write the criterion a tester can run, with the number the sources gave; "
                    "when no number was given, say at the review what has to be decided."
                ),
                flags=[key],
            )
        )
    return issues


@safe_node(node_ids.VALIDATOR)
def validator_node(  # noqa: D103, PLR0915, PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    decision_settings = context.element(DecisionSettings)
    decision_providers = context.element(DecisionProviders)
    run_config = step.run_config
    entries = step.entries

    spec_items = live_items(
        entries, entries.read_artifact(step.project_id, kinds.REQUIREMENT_SPECIFICATION)
    )
    backlog_items = live_items(
        entries, entries.read_artifact(step.project_id, kinds.PRODUCT_BACKLOG)
    )
    analysis_items: list[ItemRecord] = []
    analysis_record = entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    if analysis_record is not None:
        analysis_items = live_items(entries, analysis_record)
    open_issues = [entry for entry in analysis_items if is_open_question(entry)]

    iteration = int(state["iteration_count"]) + 1
    draft: ValidatorOutput = invoke(
        roles.VALIDATOR,
        context,
        ValidatorOutput,
        {
            "output_language": run_config.output_language.english_name,
            "categories": value_lines("validation_category"),
            "specification": prompt_views(spec_items) if spec_items else EMPTY_INPUT,
            "backlog": prompt_views(backlog_items) if backlog_items else EMPTY_INPUT,
            "open_issues": prompt_views(open_issues) if open_issues else "(empty)",
            "iteration": str(iteration),
            "directive": step.brief.instruction(),
        },
        validation_fields(),
    )

    # The shapes that always fail a test are checked here, so a model that looked past one cannot
    # pass it: the issues join the report and the run takes the rework path it already has.
    _fail_on_untestable(draft, spec_items)

    # Gate point 3/3 (validation_status_review): the decision layer of the run, when on,
    # reviews the validator's verdict; a high-confidence override can pass or fail the run, a
    # low-confidence one keeps the LLM's, a very low one flags human review.
    status_spec = DecisionSpec(
        name="validation_passes",
        kind="noul",
        criteria=(
            "taken together, the artifacts satisfy all nine validation dimensions "
            "(completeness, consistency, ambiguity, correctness, feasibility, "
            "testability, traceability, stakeholder coverage, conflicts) — true passes"
        ),
        default=(draft.status is ValidationVerdict.PASS),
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
            "llm_verdict": draft.status,
            "llm_issues": [
                {
                    "category": issue.category,
                    "severity": issue.severity,
                    "description": issue.description,
                }
                for issue in draft.issues
            ],
            "requirement_count": len(spec_items),
            "backlog_count": len(backlog_items),
            "iteration_count": iteration,
        },
        [status_spec, human_spec],
        providers=decision_providers,
    )
    final_status = draft.status
    status_applied: AppliedDecision | None = None
    human_applied: AppliedDecision | None = None
    if decision_result is not None:
        policy = confidence_policy(decision_settings)
        status_applied = apply_confidence_policy(decision_result, status_spec, final_status, policy)
        human_applied = apply_confidence_policy(decision_result, human_spec, False, policy)  # noqa: FBT003 - older than the rule
        verdict = decision_result.value("validation_passes")
        if status_applied.is_applied and verdict is not None:
            final_status = ValidationVerdict.PASS if verdict else ValidationVerdict.FAIL
        applied_items = [status_applied, human_applied]
        bits = [f"llm={draft.status}", f"final={final_status}"]
        if human_applied.needs_human:
            bits.append("flagged for human attention")
        log_decision(
            node_ids.VALIDATOR,
            "validation_status_review",
            decision_result,
            applied_items,
            f"{decision_result.provider} reviewed the validation verdict ({' · '.join(bits)})",
        )

    known: Known = {
        entry["key"]: {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }
        for entry in spec_items + backlog_items
    }
    report = step.changes.create_artifact(
        step.project_id,
        kinds.VALIDATION_REPORT,
        title=f"Verification report, iteration {iteration}",
        content={
            "iteration": iteration,
            "status": final_status,
            "checks": [check.model_dump(mode="json") for check in draft.checks],
        },
        summary=f"{len(draft.issues)} issue(s)",
    )
    for issue in draft.issues:
        content = issue.model_dump(mode="json", exclude={"ref", "flags"})
        content["status"] = ValidationIssueStatus.OPEN  # the schema's readOnly lifecycle field
        item_ref = step.changes.add_item(
            report["artifact_id"],
            kinds.VALIDATION_ISSUE,
            content,
        )
        item = dict(item_ref)
        # flags cite item keys: a model word that isn't a key is dropped
        # (logged) — the model sometimes writes a topic word like "backlog"
        # instead of a specific item key such as "US-001".
        valid_flags = [f for f in issue.flags if key_of(f) in known]
        dropped_flags = [key_of(f) for f in issue.flags if f not in valid_flags]
        if dropped_flags:
            logger.warning(
                "validator flags normalized",
                issue_ref=str(issue.ref),
                dropped=dropped_flags,
            )
        link_each(step, str(item["item_id"]), kinds.FLAGS, known, valid_flags)

    updates: REStateUpdate = {
        "validation_report": report,
        "iteration_count": iteration,
        "response_validator_status": final_status,
    }
    if final_status is ValidationVerdict.PASS:
        updates["status"] = RunStatus.SUCCEEDED
        updates["current_stage"] = stage_names.DONE
    elif _goes_back_to_the_writer(state, updates, context.element(WorkflowVersion).number):
        updates["rework_directives"] = _validation_directives(context, iteration, draft)
    tell_user(context, step, draft)
    return updates


def _goes_back_to_the_writer(state: REState, updates: REStateUpdate, workflow_version: int) -> bool:
    """The edges of the definition send the run back to the requirement engineer after this
    check; a check that the limit of that edge stops leaves no directive that nobody would read."""
    after: REState = {**state, **updates, "trail": [*state.get("trail", []), node_ids.VALIDATOR]}
    return next_node(node_ids.VALIDATOR, after, workflow_version) == node_ids.REQUIREMENT_ENGINEER


# The documents that a failed validation sends back to be written again.
REWRITTEN_AFTER_VALIDATION = (kinds.REQUIREMENT_SPECIFICATION, kinds.PRODUCT_BACKLOG)


def _validation_directives(
    context: RunContext, iteration: int, draft: ValidatorOutput
) -> list[str]:
    """What a failed validation found, for each step that writes again what it checked: without
    it the step is asked to write its document again with no word about what failed."""
    found = "\n".join(
        f"- [{issue.category}] {issue.title}: {issue.description}" for issue in draft.issues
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
        for node in writers_of(REWRITTEN_AFTER_VALIDATION)
    ]
