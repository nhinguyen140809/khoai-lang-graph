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
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    kinds,
    node_ids,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    definition_of_run,
)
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
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.validation_pass import (
    FoundIssue,
    ValidationPass,
    analysis_items,
    issues_summary,
    report_title,
    reviewed_verdict,
    untestable_requirements,
    verdict_updates,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.validator_loop import (
    validate_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    validation_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import value_lines
from khoailanggraph.modules.workflow.requirements_graph.outputs.validation_outputs import (
    ValidationIssueDraft,
    ValidatorOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
    safe_node,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    works_with_tools,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT

logger = structlog.get_logger(__name__)


def _fail_on_untestable(draft: ValidatorOutput, spec_items: Sequence[ItemRecord]) -> None:
    """Turn the checks the code can make into issues of this report, and fail it when one fires."""
    unchecked = untestable_issues(spec_items)
    if not unchecked:
        return
    draft.issues = [*draft.issues, *unchecked]
    draft.status = ValidationVerdict.FAIL


def untestable_issues(spec_items: Sequence[ItemRecord]) -> list[ValidationIssueDraft]:
    """The issues of the requirements that cannot be tested. They are appended to the issues of
    the report, so the rework loop of the run handles them every time and no run fails over a
    sentence."""
    issues: list[ValidationIssueDraft] = []
    untestable = untestable_requirements(spec_items)
    for index, item in enumerate(spec_items, start=1):
        key = str(item["key"])
        missing = untestable.get(key)
        if missing is None:
            continue
        requirement = content_of(item, SpecRequirementContent)
        issues.append(
            ValidationIssueDraft(
                ref=f"check{index:03d}",
                title=f"{key} cannot be tested",
                category="specification",
                severity=IssueSeverity.HIGH,
                description=f"{key} '{requirement.title}' has {missing}.",
                suggestion=(
                    "Write the criterion a tester can run, with the number the sources gave; "
                    "when no number was given, say at the review what has to be decided."
                ),
                flags=[key],
            )
        )
    return issues


@safe_node(node_ids.VALIDATOR)
def validator_node(  # noqa: PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    """The validation step: the verdict on the documents, and the issues that it sends back."""
    run_definition = definition_of_run(context.element(WorkflowVersion).number)
    if works_with_tools(run_definition, roles.VALIDATOR):
        return validate_with_tools(state, context, step, run_definition)
    run_config = step.run_config
    entries = step.entries

    spec_items = live_items(
        entries, entries.read_artifact(step.project_id, kinds.REQUIREMENT_SPECIFICATION)
    )
    backlog_items = live_items(
        entries, entries.read_artifact(step.project_id, kinds.PRODUCT_BACKLOG)
    )
    open_issues = [entry for entry in analysis_items(step) if is_open_question(entry)]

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
    found = [
        FoundIssue(issue.title, issue.category, issue.severity, issue.description)
        for issue in draft.issues
    ]
    final_status = reviewed_verdict(
        context,
        ValidationPass(iteration, draft.status, found, len(spec_items), len(backlog_items)),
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
        title=report_title(iteration),
        content={
            "iteration": iteration,
            "status": final_status,
            "checks": [check.model_dump(mode="json") for check in draft.checks],
        },
        summary=issues_summary(len(draft.issues)),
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
    tell_user(context, step, draft)
    return verdict_updates(state, context, (report, iteration, final_status), found)
