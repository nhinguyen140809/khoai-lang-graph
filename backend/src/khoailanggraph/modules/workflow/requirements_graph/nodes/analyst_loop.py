"""The analyst when it works with tools: it reads the interviews and the analysis with its tools,
writes the items of the analysis with their links, several of a kind in one call, and hands in the
rest of its analysis to end its step."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.issues import IssueStatus
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_view_chunks,
    title_chunks,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    read_stored_plan,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import review_for
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import set_summary
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import tell_user
from khoailanggraph.modules.workflow.requirements_graph.outputs.analysis_outputs import (
    AmbiguityIssueDraft,
    AnalysisSubmission,
    AnalyzedRequirementDraft,
    AssumptionDraft,
    ConflictDraft,
    LatentNeedDraft,
    RawRequirementDraft,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import analysis_fields
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.modules.workflow.requirements_graph.step.state import AnalystVerdict
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopDocument,
    RoleLoop,
    document_id,
    hand_in_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import DraftKind

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REState,
        REStateUpdate,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext

# The title of the analysis of a project, which the step creates when there is none yet.
ANALYSIS_TITLE = "Requirements analysis"
# The kinds of item that an analysis must hold before the analyst may hand it in: the needs that
# the interviews state, and the requirements that the specification is written from.
REQUIRED_KINDS = (kinds.RAW_REQUIREMENT, kinds.ANALYZED_REQUIREMENT)

# The kinds of item that the analyst writes, each under the list of the analysis output that
# holds its drafts, with the fields of its draft that are links.
_ANALYSIS_DRAFTS = {
    "raw_requirements": DraftKind(
        kinds.RAW_REQUIREMENT,
        RawRequirementDraft,
        {"stated_by": kinds.STATED_BY, "evidenced_by": kinds.EVIDENCED_BY},
    ),
    "latent_needs": DraftKind(
        kinds.LATENT_NEED,
        LatentNeedDraft,
        {"evidenced_by": kinds.EVIDENCED_BY, "involves": kinds.INVOLVES},
    ),
    "analyzed_requirements": DraftKind(
        kinds.ANALYZED_REQUIREMENT,
        AnalyzedRequirementDraft,
        {"derived_from": kinds.DERIVED_FROM, "involves": kinds.INVOLVES},
    ),
    "assumptions": DraftKind(kinds.ASSUMPTION, AssumptionDraft, {"concerns": kinds.CONCERNS}),
    "ambiguity_issues": DraftKind(
        kinds.AMBIGUITY_ISSUE,
        AmbiguityIssueDraft,
        {"concerns": kinds.CONCERNS, "resolved_by": kinds.RESOLVED_BY},
    ),
    "conflicts": DraftKind(
        kinds.CONFLICT,
        ConflictDraft,
        {"concerns": kinds.CONCERNS, "involves": kinds.INVOLVES, "resolved_by": kinds.RESOLVED_BY},
    ),
}


def analysis_drafts(topics: Sequence[str]) -> tuple[DraftKind, ...]:
    """The kinds of item that the analyst writes, each with the closed fields of the analysis
    output that are fields of its draft, such as the topic of the plan that a raw requirement is
    about."""
    fields = analysis_fields(topics)
    return tuple(
        replace(
            spec,
            closed_fields=tuple(
                replace(field, path=field.path.removeprefix(f"{output_list}."))
                for field in fields
                if field.path.startswith(f"{output_list}.")
            ),
        )
        for output_list, spec in _ANALYSIS_DRAFTS.items()
    )


# What the analyst brings to the loop of a role that works with tools.
def _analyst_loop(topics: Sequence[str]) -> RoleLoop[AnalysisSubmission]:
    return RoleLoop(
        roles.ANALYST,
        node_ids.ANALYST,
        LoopDocument(
            kinds.REQUIREMENTS_ANALYSIS,
            ANALYSIS_TITLE,
            {"key_findings": [], "open_questions": []},
        ),
        analysis_drafts(topics),
        AnalysisSubmission,
        REQUIRED_KINDS,
    )


def analyse_with_tools(
    state: REState,
    context: RunContext,
    step: StepContext,
    definition: WorkflowDefinition,
) -> REStateUpdate:
    """The step of the analyst as a loop of tool calls."""
    plan = read_stored_plan(step)
    topics: list[str] = [] if plan is None else plan.get("topics", [])
    current = live_items(
        step.entries, step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    )
    role_loop = _analyst_loop(topics)
    submission = hand_in_with_tools(
        context,
        step,
        definition,
        role_loop,
        {
            "output_language": step.run_config.output_language.english_name,
            "topics": "\n".join(topics),
            "personas": prompt_view_chunks(orchestrator.personas_of(step.entries, step.project_id)),
            "current_analysis": title_chunks(current),
            "directive": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_ANALYSIS)),
        },
    )
    artifact_id = document_id(step, role_loop.document)
    step.changes.update_artifact_content(
        artifact_id,
        {"key_findings": submission.key_findings, "open_questions": submission.open_questions},
    )
    set_summary(step, artifact_id, submission.summary)
    tell_user(context, step, submission)
    update = review_for(state, node_ids.CHECKPOINT_ANALYSIS, submission)
    update["response_analyst_status"] = (
        AnalystVerdict.NEEDS_INTERVIEWS if _unresolved_conflicts(step) else AnalystVerdict.OK
    )
    return update


def _unresolved_conflicts(step: StepContext) -> bool:
    """Whether a conflict of the analysis is open and no resolution is proposed for it: only new
    interviews can settle it."""
    record = step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    return any(
        conflict["content"].get("status") == IssueStatus.OPEN
        and not conflict["content"].get("proposed_resolutions")
        for conflict in of_kind(live_items(step.entries, record), kinds.CONFLICT)
    )
