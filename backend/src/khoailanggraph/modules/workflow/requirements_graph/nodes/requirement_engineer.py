"""The requirement engineer: writes the requirement specification from the analysis, after the
questions it may ask, and closes the issues that the new version resolves."""

from collections.abc import Sequence

import structlog

from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
from khoailanggraph.modules.artifacts.domain.errors import StaleItemError
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
from khoailanggraph.modules.workflow.application.ports import (
    ItemRecord,
)
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.open_issues import (
    is_open_question,
)
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_views,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as definition,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import (
    AskFirst,
    ask_before_writing,
    review_for,
)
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
from khoailanggraph.modules.workflow.requirements_graph.nodes.analysis_sections import (
    analysis_sections,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.type_priority_review import (
    RequirementUnderReview,
    TypeAndPriority,
    reviewed_types_and_priorities,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    specification_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
    SpecificationQuestionsOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    EngineerOutput,
    ResolutionDraft,
)
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    ItemRef,
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    StepContext,
    safe_node,
)
from khoailanggraph.shared.files.prompt_files import load_text

logger = structlog.get_logger(__name__)


def _normalize_engineer_derived_from(draft: EngineerOutput, known: Known) -> None:
    """Keep derived_from lawful: only analyzed_requirement refs.

    The trace law allows derived_from only between spec_requirement and
    analyzed_requirement. The engineer sometimes cites a latent need it
    promoted into a requirement — a ref of another kind is dropped (logged)
    as long as at least one AR ref remains; a requirement with no AR ref
    at all still fails honestly.
    """
    for spec_draft in draft.requirements:
        lawful = [
            ref
            for ref in spec_draft.derived_from
            if kind_of(known, ref) == kinds.ANALYZED_REQUIREMENT
        ]
        dropped = [key_of(ref) for ref in spec_draft.derived_from if ref not in lawful]
        if dropped:
            logger.warning(
                "engineer derived_from normalized",
                requirement=str(spec_draft.ref),
                dropped=dropped,
                kept=lawful,
            )
            spec_draft.derived_from = lawful


def _close_resolved(
    step: StepContext,
    analysis_items: Sequence[ItemRecord],
    resolutions: Sequence[ResolutionDraft],
) -> None:
    """The questions this specification answers are closed on the analysis itself.

    An ambiguity left open is a hole the validator reports again in every iteration and a tester
    can never fill, so the requirement that settles it records the decision where the question was
    raised. A question that is not open (already resolved, dismissed, or written by another run) is
    left as it is.
    """
    open_questions: dict[str, ItemRecord] = {
        str(entry["key"]): entry for entry in analysis_items if is_open_question(entry)
    }
    for resolution in resolutions:
        entry = open_questions.get(str(resolution.ambiguity))
        if entry is None:
            logger.warning(
                "resolution of a question that is not open",
                ambiguity=resolution.ambiguity,
            )
            continue
        try:
            step.changes.update_item_content(
                str(entry["item_id"]),
                {"status": "resolved", "resolution": str(resolution.resolution)},
                reason=ChangeReason.GENERATED,
                expected_version=int(entry["version"]),
            )
        except StaleItemError:
            logger.warning(
                "question changed while the step closed it",
                ambiguity=resolution.ambiguity,
            )


SPEC_ASK_TASK = load_text(definition.GRAPH_PACKAGE, "_specification_questions", 1)

SPEC_WRITE_TASK = load_text(definition.GRAPH_PACKAGE, "_specification_write", 1)

SPEC_ASKS = AskFirst(
    roles.REQUIREMENT_ENGINEER, node_ids.ASK_SPEC, SpecificationQuestionsOutput, SPEC_ASK_TASK
)


@safe_node(node_ids.REQUIREMENT_ENGINEER)
def requirement_engineer_node(  # noqa: D103, PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    run_config = step.run_config
    entries = step.entries
    known = known_of(step)

    analysis_items: list[ItemRecord] = []
    analysis_record = entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    if analysis_record is not None:
        analysis_items = live_items(entries, analysis_record)
    for entry in analysis_items:
        known[entry["key"]] = {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }

    spec_record = entries.read_artifact(step.project_id, kinds.REQUIREMENT_SPECIFICATION)
    current_items = live_items(entries, spec_record)
    current_lines = prompt_views(current_items) if current_items else "(empty)"

    inputs = {
        "output_language": run_config.output_language.english_name,
        **analysis_sections(analysis_items),
        "current_specification": current_lines,
        "directive": step.brief.instruction(
            step.brief.decisions(node_ids.CHECKPOINT_ANALYSIS),
            step.brief.decisions(node_ids.CHECKPOINT_SPEC),
        ),
    }
    asked = ask_before_writing(state, context, step, SPEC_ASKS, inputs)
    if asked.waits:
        return asked.update
    draft: EngineerOutput = invoke(
        roles.REQUIREMENT_ENGINEER,
        context,
        EngineerOutput,
        {**inputs, "task": SPEC_WRITE_TASK},
        specification_fields(),
    )

    reviewed = reviewed_types_and_priorities(
        context,
        [
            RequirementUnderReview(
                str(spec_draft.ref),
                spec_draft.title,
                spec_draft.statement,
                spec_draft.acceptance_criteria,
                TypeAndPriority(spec_draft.type, ListedKey(spec_draft.priority)),
            )
            for spec_draft in draft.requirements
        ],
        draft.scope,
        draft.out_of_scope,
    )
    for spec_draft, chosen in zip(draft.requirements, reviewed, strict=True):
        spec_draft.type, spec_draft.priority = chosen.type, chosen.priority

    _normalize_engineer_derived_from(draft, known)

    if spec_record is not None:
        ref = step.changes.update_artifact_content(
            spec_record["artifact_id"],
            {
                "purpose": draft.purpose,
                "scope": draft.scope,
                "out_of_scope": draft.out_of_scope,
                "definitions": [item.model_dump(mode="json") for item in draft.definitions],
            },
        )
        artifact_id: str = str(ref["artifact_id"])
        set_summary(step, artifact_id, draft.summary)
    else:
        created = step.changes.create_artifact(
            step.project_id,
            kinds.REQUIREMENT_SPECIFICATION,
            title="Requirement specification",
            content={
                "purpose": draft.purpose,
                "scope": draft.scope,
                "out_of_scope": draft.out_of_scope,
                "definitions": [item.model_dump(mode="json") for item in draft.definitions],
            },
            summary=draft.summary,
        )
        artifact_id = str(created["artifact_id"])

    written: list[ItemRef] = []
    drafts = DraftWriter(step.changes, artifact_id, current_items, known)
    for spec_draft in draft.requirements:
        content = spec_draft.model_dump(
            mode="json",
            exclude={"ref", "supersedes", "derived_from", "depends_on"},
        )
        item = drafts.write(
            kinds.SPEC_REQUIREMENT,
            content,
            ref=str(spec_draft.ref),
            supersedes=spec_draft.supersedes,
        )
        written.append(item)
        link_each(step, str(item["item_id"]), kinds.DERIVED_FROM, known, spec_draft.derived_from)
    # depends_on links need every ref → key mapping: attach them after all writes.
    for spec_draft, item in zip(draft.requirements, written, strict=True):
        link_each(step, str(item["item_id"]), kinds.DEPENDS_ON, known, spec_draft.depends_on)

    _close_resolved(step, analysis_items, draft.resolutions)
    tell_user(context, step, draft)
    return asked.update | review_for(state, node_ids.CHECKPOINT_SPEC, draft)
