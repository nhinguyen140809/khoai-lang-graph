"""The analyst when it works with tools: it reads the interviews and the analysis with its tools,
writes the items of the analysis with their links, several of a kind in one call, and hands in the
rest of its analysis to end its step."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.issues import IssueStatus
from khoailanggraph.modules.workflow.application.step_agents import (
    ToolLoopAgent,
    ToolLoopSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    item_title,
    prompt_view_chunks,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    read_stored_plan,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import access_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import review_for
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import (
    known_of,
    set_summary,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    prompt_messages,
    tell_user,
)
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
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.step.state import AnalystVerdict
from khoailanggraph.modules.workflow.requirements_graph.tools.loop_words import (
    STEP_CONTEXT_WORDS,
    STEP_LOOP_WORDS,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.read_tools import ReadScope
from khoailanggraph.modules.workflow.requirements_graph.tools.tool_registry import (
    StepTools,
    tools_of,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import (
    DocumentWrites,
    DraftKind,
)
from khoailanggraph.shared.agents.context import SectionChunk
from khoailanggraph.shared.agents.loop import LoopLimits
from khoailanggraph.shared.agents.middleware.loop_context import (
    LoopContext,
    LoopContextLimits,
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.domain.role_execution import RoleExecution
    from khoailanggraph.modules.workflow.domain.run_config import RunParameters
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REState,
        REStateUpdate,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.shared.agents.tokens import TokenEstimator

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


class LoopLimitMissingError(LookupError):
    """A role that works with tools does not name the run parameter of one of its limits."""


def analyse_with_tools(
    state: REState,
    context: RunContext,
    step: StepContext,
    execution: RoleExecution,
    definition: WorkflowDefinition,
) -> REStateUpdate:
    """The step of the analyst as a loop of tool calls."""
    artifact_id = _analysis_id(step)
    known = known_of(step)
    current = live_items(
        step.entries, step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    )
    writes = DocumentWrites(
        step,
        artifact_id,
        DraftWriter(step.changes, artifact_id, current, known),
        known,
        definition.documents.link_types(),
    )
    plan = read_stored_plan(step)
    topics: list[str] = [] if plan is None else plan.get("topics", [])
    readable = access_of(node_ids.ANALYST).reads
    scope = ReadScope(
        step.entries,
        step.project_id,
        tuple(definition.documents.artifact_kinds() if readable is None else sorted(readable)),
    )
    step_tools = StepTools(
        scope,
        context.element(AgentSettings),
        writes,
        analysis_drafts(topics),
        AnalysisSubmission,
        REQUIRED_KINDS,
    )
    client = context.client_of(roles.ANALYST)
    messages = prompt_messages(
        roles.ANALYST,
        client,
        {
            "output_language": step.run_config.output_language.english_name,
            "topics": "\n".join(topics),
            "personas": prompt_view_chunks(orchestrator.personas_of(step.entries, step.project_id)),
            "current_analysis": _title_chunks(current),
            "directive": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_ANALYSIS)),
        },
        definition,
    )
    settings = ToolLoopSettings(
        tools_of(execution.tools, step_tools),
        _limits(execution, step.run_config.parameters),
        STEP_LOOP_WORDS,
        _context(execution, client.token_estimator),
    )
    agent = ToolLoopAgent(client, settings, AnalysisSubmission)
    submission = agent.hand_in(messages)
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


def _analysis_id(step: StepContext) -> str:
    """The id of the analysis of the project, which the step creates when there is none yet, so
    that the tools write their items into it."""
    record = step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    if record is not None:
        return record["artifact_id"]
    created = step.changes.create_artifact(
        step.project_id,
        kinds.REQUIREMENTS_ANALYSIS,
        title=ANALYSIS_TITLE,
        content={"key_findings": [], "open_questions": []},
    )
    return created["artifact_id"]


def _title_chunks(items: list[ItemRecord]) -> list[SectionChunk]:
    """One line for each item, a chunk of its own: its key, its kind and its title."""
    return [
        SectionChunk(
            f"{item['key']} {item['kind']}: {item['content'].get('title', '')}",
            item["key"],
            item_title(item),
        )
        for item in sorted(items, key=lambda item: str(item["key"]))
    ]


def _limits(execution: RoleExecution, parameters: RunParameters) -> LoopLimits:
    """The limits of the loop, read from the run parameters that the role names."""
    names = (execution.max_turns_parameter, execution.max_tool_calls_parameter)
    if names[0] is None or names[1] is None:
        raise LoopLimitMissingError(execution)
    return LoopLimits(int(getattr(parameters, names[0])), int(getattr(parameters, names[1])))


def _context(execution: RoleExecution, estimator: TokenEstimator) -> LoopContext:
    """The size of the conversation of the loop, as the definition gives it."""
    limits = LoopContextLimits(execution.result_max_tokens, execution.clear_above_tokens)
    return LoopContext(limits, STEP_CONTEXT_WORDS, estimator)


def _unresolved_conflicts(step: StepContext) -> bool:
    """Whether a conflict of the analysis is open and no resolution is proposed for it: only new
    interviews can settle it."""
    record = step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    return any(
        conflict["content"].get("status") == IssueStatus.OPEN
        and not conflict["content"].get("proposed_resolutions")
        for conflict in of_kind(live_items(step.entries, record), kinds.CONFLICT)
    )
