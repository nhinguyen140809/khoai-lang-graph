"""The analyst: turns the interviews into raw requirements and concerns, each linked to the messages
that say it, and decides whether the stakeholders are interviewed again."""

from collections.abc import Sequence
from typing import Protocol

import structlog

from khoailanggraph.modules.artifacts.domain.content.issues import IssueStatus
from khoailanggraph.modules.artifacts.domain.content.items import InterviewMessageContent
from khoailanggraph.modules.workflow.application.ports import (
    EntryReader,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext, WorkflowVersion
from khoailanggraph.modules.workflow.domain.role_execution import ExecutionMode
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_views,
    transcript_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    definition_of_run,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interviews import (
    INTERVIEWER_KEY,
    transcript_of,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    read_stored_plan,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import review_for
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import (
    Known,
    key_of,
    kind_of,
    known_of,
    link_each,
    set_summary,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.analyst_loop import (
    ANALYSIS_TITLE,
    analyse_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.analysis_outputs import (
    AnalystOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    analysis_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    EvidencedBy,
    ItemLink,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    AnalystVerdict,
    ItemRef,
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
    safe_node,
)
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

logger = structlog.get_logger(__name__)


def _answer_to(entries: EntryReader, known: Known, key: str) -> str:
    """The key of the answer to `key` when `key` names a question, else `key` itself.

    A question holds nothing that the person said, so it is evidence of nothing."""
    persona, _, position = key.rpartition("#")
    reply = f"{persona}#{int(position) + 1}" if position.isdigit() else ""
    if key not in known or reply not in known:
        return key
    speakers = [
        content_of(entries.read_item(known[name]["item_id"]), InterviewMessageContent).speaker
        for name in (key, reply)
    ]
    return reply if speakers[0] == INTERVIEWER_KEY != speakers[1] else key


class _Draft(Protocol):
    """A draft of the analyst that may write again an item the analysis holds."""

    @property
    def ref(self) -> str: ...

    @property
    def supersedes(self) -> Sequence[str]: ...


def _evidence_links(
    step: StepContext,
    source_id: str,
    known: Known,
    evidence: Sequence[EvidencedBy],
) -> None:
    """One `evidenced_by` link per answer, with the words of the answer that it quotes."""
    seen: set[str] = set()
    for entry in evidence:
        message = _answer_to(step.entries, known, entry.message)
        if message in seen:
            continue
        seen.add(message)
        link = entry.as_link().model_copy(update={"message": message})
        link_each(step, source_id, kinds.EVIDENCED_BY, known, [link])


# Valid target kinds per link field, from definition.v2.json link_types.
_PERSONA = frozenset({kinds.PERSONA})

_MSG = frozenset({kinds.INTERVIEW_MESSAGE})

_REQ_LEVEL = frozenset({kinds.RAW_REQUIREMENT, kinds.ANALYZED_REQUIREMENT, kinds.SPEC_REQUIREMENT})

_AR_OR_RAW = frozenset({kinds.RAW_REQUIREMENT, kinds.LATENT_NEED})


def _normalize_analyst_links(analysis: AnalystOutput, known: Known) -> None:
    """Drop link refs whose target kind the trace law doesn't allow for
    that field.
    AR derived_from is normalized SEPARATELY after RAW items are in `known`."""
    for latent in analysis.latent_needs:
        latent.involves = _keep_valid(latent.involves, known, _PERSONA)
    for ar in analysis.analyzed_requirements:
        ar.involves = _keep_valid(ar.involves, known, _PERSONA)
    for conflict in analysis.conflicts:
        conflict.involves = _keep_valid(conflict.involves, known, _PERSONA)


def _keep_valid_concerns(analysis: AnalystOutput, known: Known) -> None:
    """Drop what an assumption, an ambiguity or a conflict is about when it is no requirement. The
    requirements of the same answer are written, and so known, before."""
    for assumption in analysis.assumptions:
        assumption.concerns = _keep_valid(assumption.concerns, known, _REQ_LEVEL)
    for ambiguity in analysis.ambiguity_issues:
        ambiguity.concerns = _keep_valid(ambiguity.concerns, known, _REQ_LEVEL)
    for conflict in analysis.conflicts:
        conflict.concerns = _keep_valid(conflict.concerns, known, _REQ_LEVEL)


def _keep_valid[RefT: str | ItemLink](
    references: list[RefT],
    known: Known,
    valid_kinds: frozenset[str],
) -> list[RefT]:
    kept = [ref for ref in references if kind_of(known, ref) in valid_kinds]
    dropped = [key_of(ref) for ref in references if ref not in kept]
    if dropped:
        logger.warning(
            "analyst link refs filtered",
            dropped=dropped,
            valid_kinds=sorted(valid_kinds),
        )
    return kept


@safe_node(node_ids.ANALYST)
def analyst_node(  # noqa: C901, D103, PLR0912, PLR0915, PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    definition = definition_of_run(context.element(WorkflowVersion).number)
    execution = definition.roles.execution_of(roles.ANALYST)
    if execution.mode is ExecutionMode.TOOL_LOOP:
        return analyse_with_tools(state, context, step, execution, definition)
    run_config = step.run_config
    entries = step.entries
    known = known_of(step)

    personas = orchestrator.personas_of(step.entries, step.project_id)
    transcript_rendered = (
        "\n".join(
            line
            for persona in personas
            for line in transcript_lines(
                persona["key"],
                entries.read_items(transcript_of(step, persona)[0]["artifact_id"]),
            )
        )
        or "(no interviews yet)"
    )
    plan = read_stored_plan(step)
    plan_topic_values = [] if plan is None else plan.get("topics", [])
    topics = "\n".join(plan_topic_values)

    analysis_record = entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    current_items = live_items(entries, analysis_record)
    current_lines = prompt_views(current_items) if current_items else "(empty)"

    analysis: AnalystOutput = invoke(
        roles.ANALYST,
        context,
        AnalystOutput,
        {
            "output_language": run_config.output_language.english_name,
            "topics": topics,
            "personas": prompt_views(personas),
            "transcripts": str(transcript_rendered),
            "current_analysis": current_lines,
            "directive": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_ANALYSIS)),
        },
        analysis_fields(plan_topic_values),
    )

    if analysis_record is not None:
        analysis_ref = step.changes.update_artifact_content(
            analysis_record["artifact_id"],
            {
                "key_findings": analysis.key_findings,
                "open_questions": analysis.open_questions,
            },
        )
        artifact_id: str = str(analysis_ref["artifact_id"])
        set_summary(step, artifact_id, analysis.summary)
    else:
        created = step.changes.create_artifact(
            step.project_id,
            kinds.REQUIREMENTS_ANALYSIS,
            title=ANALYSIS_TITLE,
            content={
                "key_findings": analysis.key_findings,
                "open_questions": analysis.open_questions,
            },
            summary=analysis.summary,
        )
        artifact_id = str(created["artifact_id"])

    drafts = DraftWriter(step.changes, artifact_id, current_items, known)

    def write(
        kind: ItemKind,
        draft: _Draft,
        content: dict[str, object],
    ) -> ItemRef:
        """Write one item of the response, or write one the analysis already holds again."""
        return drafts.write(kind, content, ref=str(draft.ref), supersedes=draft.supersedes)

    _normalize_analyst_links(analysis, known)

    for draft in analysis.raw_requirements:
        item = write(
            kinds.RAW_REQUIREMENT,
            draft,
            draft.model_dump(
                mode="json", exclude={"ref", "supersedes", "stated_by", "evidenced_by"}
            ),
        )
        link_each(step, item["item_id"], kinds.STATED_BY, known, [draft.stated_by])
        _evidence_links(step, item["item_id"], known, draft.evidenced_by)

    for latent in analysis.latent_needs:
        item = write(
            kinds.LATENT_NEED,
            latent,
            latent.model_dump(
                mode="json", exclude={"ref", "supersedes", "evidenced_by", "involves"}
            ),
        )
        _evidence_links(step, item["item_id"], known, latent.evidenced_by)
        link_each(step, item["item_id"], kinds.INVOLVES, known, latent.involves)

    # AR derived_from is normalized here — after RAW items are in `known`:
    # the model may cite a latent_need it promoted; the trace law only
    # allows derived_from between analyzed_requirement and raw_requirement
    # or latent_need, and a ref of any other kind is dropped (logged).
    for analyzed_draft in analysis.analyzed_requirements:
        analyzed_draft.derived_from = _keep_valid(analyzed_draft.derived_from, known, _AR_OR_RAW)

    for analyzed_draft in analysis.analyzed_requirements:
        item = write(
            kinds.ANALYZED_REQUIREMENT,
            analyzed_draft,
            analyzed_draft.model_dump(
                mode="json", exclude={"ref", "supersedes", "derived_from", "involves"}
            ),
        )
        link_each(step, item["item_id"], kinds.DERIVED_FROM, known, analyzed_draft.derived_from)
        link_each(step, item["item_id"], kinds.INVOLVES, known, analyzed_draft.involves)

    _keep_valid_concerns(analysis, known)

    for assumption in analysis.assumptions:
        item = write(
            kinds.ASSUMPTION,
            assumption,
            assumption.model_dump(mode="json", exclude={"ref", "supersedes", "concerns"}),
        )
        link_each(step, item["item_id"], kinds.CONCERNS, known, assumption.concerns)

    for ambiguity in analysis.ambiguity_issues:
        content = ambiguity.model_dump(
            mode="json", exclude={"ref", "supersedes", "concerns", "resolved_by"}
        )
        item = write(kinds.AMBIGUITY_ISSUE, ambiguity, content)
        link_each(step, item["item_id"], kinds.CONCERNS, known, ambiguity.concerns)
        if ambiguity.resolved_by is not None:
            link_each(step, item["item_id"], kinds.RESOLVED_BY, known, [ambiguity.resolved_by])

    for conflict in analysis.conflicts:
        content = conflict.model_dump(
            mode="json", exclude={"ref", "supersedes", "concerns", "involves", "resolved_by"}
        )
        item = write(kinds.CONFLICT, conflict, content)
        link_each(step, item["item_id"], kinds.CONCERNS, known, conflict.concerns)
        link_each(step, item["item_id"], kinds.INVOLVES, known, conflict.involves)
        if conflict.resolved_by is not None:
            link_each(step, item["item_id"], kinds.RESOLVED_BY, known, [conflict.resolved_by])

    unresolved = [
        issue
        for issue in analysis.conflicts
        if issue.status is IssueStatus.OPEN and not issue.proposed_resolutions
    ]
    tell_user(context, step, analysis)
    update = review_for(state, node_ids.CHECKPOINT_ANALYSIS, analysis)
    update["response_analyst_status"] = (
        AnalystVerdict.NEEDS_INTERVIEWS if unresolved else AnalystVerdict.OK
    )
    return update
