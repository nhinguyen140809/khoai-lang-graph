"""The validator when it works with tools: it reads the specification and the backlog with its
tools, writes the issues that it finds with the items they flag, several in one call, and hands
in its verdict to end its step.

The verdict is refused while a requirement that cannot be tested has no issue that flags it, and a
pass is refused while a serious issue is written, so that the model writes what the code can see
instead of the step failing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.artifacts.validation_report import (
    ValidationVerdict,
)
from khoailanggraph.modules.artifacts.domain.content.issues import IssueSeverity
from khoailanggraph.modules.artifacts.domain.content.items.validation_issue import (
    ValidationIssueStatus,
)
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.open_issues import (
    is_open_question,
)
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import title_chunks
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    without_superseded,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import tell_user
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
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    validation_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import value_lines
from khoailanggraph.modules.workflow.requirements_graph.outputs.validation_outputs import (
    ValidationIssueItemDraft,
    ValidatorSubmission,
    validator_submission_for,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import (
    DraftKind,
    drafts_with_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopDocument,
    RoleLoop,
    hand_in_with_tools,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from khoailanggraph.shared.files.prompt_files import fill, load_text

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REState,
        REStateUpdate,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.shared.agents.context import SectionText

# The task of the validator when it checks the documents with its tools.
VALIDATE_WITH_TOOLS_TASK = load_text(GRAPH_PACKAGE, "_validate_with_tools", 1)
# What the model reads when it hands in while a requirement that cannot be tested has no issue.
UNTESTABLE_NOT_FLAGGED = load_text(GRAPH_PACKAGE, "_untestable_not_flagged", 1)
# What the model reads when it hands in a pass while a serious issue is written.
PASS_WITH_SERIOUS_ISSUES = load_text(GRAPH_PACKAGE, "_pass_with_serious_issues", 1)

# The value list of the definition that says how a check came out.
_CHECK_RESULT_LIST = "check_result"
# The list of the whole output of the validator that holds its issues.
_ISSUES_LIST = "issues"
# The report before the verdict: the step creates it first, so that the issues have a document to
# be written into, and fills the verdict and the checks at hand-in.
_UNDECIDED: Mapping[str, object] = {"status": ValidationVerdict.FAIL, "checks": []}


def issue_drafts() -> tuple[DraftKind, ...]:
    """The kind of item that the validator writes: an issue that flags the items it is about, open
    until the user or a later pass closes it."""
    issue = DraftKind(
        kinds.VALIDATION_ISSUE,
        ValidationIssueItemDraft,
        {"flags": kinds.FLAGS},
        kept_fields={"status": ValidationIssueStatus.OPEN},
    )
    return drafts_with_fields({_ISSUES_LIST: issue}, validation_fields())


def validate_with_tools(
    state: REState, context: RunContext, step: StepContext, definition: WorkflowDefinition
) -> REStateUpdate:
    """The step of the validator as a loop of tool calls."""
    iteration = int(state["iteration_count"]) + 1
    title = report_title(iteration)
    report = step.changes.create_artifact(
        step.project_id,
        kinds.VALIDATION_REPORT,
        title=title,
        content={"iteration": iteration, **_UNDECIDED},
    )
    report_id = report["artifact_id"]
    spec_items = live_items(
        step.entries, step.entries.read_artifact(step.project_id, kinds.REQUIREMENT_SPECIFICATION)
    )
    backlog_items = live_items(
        step.entries, step.entries.read_artifact(step.project_id, kinds.PRODUCT_BACKLOG)
    )
    untestable = untestable_requirements(spec_items)

    def refusal(submission: ValidatorSubmission) -> str | None:
        return submission_refusal(submission, _written_issues(step, report_id), untestable)

    role_loop = RoleLoop(
        roles.VALIDATOR,
        node_ids.VALIDATOR,
        LoopDocument(kinds.VALIDATION_REPORT, title),
        issue_drafts(),
        validator_submission_for(_check_results(definition), refusal),
        linked_documents=(kinds.REQUIREMENT_SPECIFICATION, kinds.PRODUCT_BACKLOG),
    )
    submission = hand_in_with_tools(
        context, step, definition, role_loop, _prompt_sections(step, iteration)
    )
    written = _written_issues(step, report_id)
    found = [_found_issue(issue) for issue in written]
    validation = ValidationPass(
        iteration, submission.status, found, len(spec_items), len(backlog_items)
    )
    final_status = reviewed_verdict(context, validation)
    step.changes.update_artifact_content(
        report_id,
        {
            "iteration": iteration,
            "status": final_status,
            "checks": [check.model_dump(mode="json") for check in submission.checks],
        },
    )
    decided = step.changes.set_artifact_summary(report_id, issues_summary(len(written)))
    tell_user(context, step, submission)
    return verdict_updates(state, context, (decided, iteration, final_status), found)


def _prompt_sections(step: StepContext, iteration: int) -> dict[str, SectionText]:
    """The sections of the prompt of the pass: the open issues of the analysis by title, and no
    item of the documents, which the model reads with its tools."""
    open_issues = [entry for entry in analysis_items(step) if is_open_question(entry)]
    return {
        "output_language": step.run_config.output_language.english_name,
        "categories": value_lines("validation_category"),
        "open_issues": title_chunks(open_issues) or EMPTY_INPUT,
        "iteration": str(iteration),
        "directive": step.brief.instruction(),
        "task": VALIDATE_WITH_TOOLS_TASK,
    }


def _found_issue(issue: ItemRecord) -> FoundIssue:
    """What an issue that the step wrote says."""
    content = issue["content"]
    return FoundIssue(
        str(content["title"]),
        str(content["category"]),
        str(content["severity"]),
        str(content["description"]),
    )


def _written_issues(step: StepContext, report_id: str) -> list[ItemRecord]:
    """The issues that the step has written into its report so far."""
    return without_superseded(step.entries.read_items(report_id))


def submission_refusal(
    submission: ValidatorSubmission, issues: list[ItemRecord], untestable: Mapping[str, str]
) -> str | None:
    """Why the submission cannot be handed in with these issues, or None when it can."""
    flagged = {key for issue in issues for link in issue["links"] for key in link["targets"]}
    missing = {key: why for key, why in untestable.items() if key not in flagged}
    if missing:
        listed = "; ".join(f"{key} has {why}" for key, why in sorted(missing.items()))
        return fill(UNTESTABLE_NOT_FLAGGED, {"requirements": listed})
    serious = [
        str(issue["key"]) for issue in issues if issue["content"]["severity"] == IssueSeverity.HIGH
    ]
    if submission.status is ValidationVerdict.PASS and serious:
        return fill(PASS_WITH_SERIOUS_ISSUES, {"keys": ", ".join(serious)})
    return None


def _check_results(definition: WorkflowDefinition) -> tuple[str, ...]:
    """The keys of the values that a check may come out as, in the value list of the definition."""
    values = definition.documents.value_lists().get(_CHECK_RESULT_LIST, [])
    return tuple(str(entry["key"]) for entry in values)
