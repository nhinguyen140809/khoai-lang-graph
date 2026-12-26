"""The requirement engineer: writes the requirement specification from the analysis, after the
questions it may ask, and closes the issues that the new version resolves."""

from collections.abc import Sequence

import structlog

from khoailanggraph.modules.artifacts.domain.content.items import LatentNeedContent
from khoailanggraph.modules.artifacts.domain.content.items.analyzed_requirement import (
    RequirementType,
)
from khoailanggraph.modules.artifacts.domain.content.items.latent_need import LatentNeedDisposition
from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
from khoailanggraph.modules.artifacts.domain.errors import StaleItemError
from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import value_meanings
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
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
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
    log_decision,
    tell_user,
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


# The field of an analyzed requirement that holds its type.
_TYPE_FIELD = "type"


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


def _priority_values() -> set[ListedKey]:
    """The keys of the priority list of the definition."""
    return {ListedKey(option["value"]) for option in _priority_options()}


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
def requirement_engineer_node(  # noqa: C901, D103, PLR0912, PLR0915, PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    decision_settings = context.element(DecisionSettings)
    decision_providers = context.element(DecisionProviders)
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

    # Only verified analysis flows back into the law the way analyst.v1 demands.
    verified_lines = prompt_views(analysis_items) if analysis_items else "(none)"

    inputs = {
        "output_language": run_config.output_language.english_name,
        "analyzed_requirements": verified_lines,
        "latent_needs": prompt_views(
            [
                entry
                for entry in analysis_items
                if entry["kind"] == kinds.LATENT_NEED
                and content_of(entry, LatentNeedContent).disposition is LatentNeedDisposition.OPEN
            ]
        )
        or "(none)",
        "assumptions": prompt_views(
            [entry for entry in analysis_items if entry["kind"] == kinds.ASSUMPTION]
        )
        or "(none)",
        "conflicts": prompt_views(
            [
                entry
                for entry in analysis_items
                if is_open_question(entry, of_kinds=frozenset({kinds.CONFLICT}))
            ]
        )
        or "(none)",
        "open_questions": prompt_views(
            [entry for entry in analysis_items if is_open_question(entry)]
        )
        or "(none)",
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

    # Gate point 2/3 (spec_type_priority_review): the decision layer of the run, when on,
    # reviews every requirement's type and priority; high-confidence answers replace the
    # engineer's, low-confidence ones keep them, very low ones flag review.
    decision_specs: list[DecisionSpec] = []
    for index, spec_draft in enumerate(draft.requirements):
        decision_specs.append(
            DecisionSpec(
                name=f"req_{index + 1:03d}_type",
                kind="choice",
                options=_type_options(),
                default=spec_draft.type,
            )
        )
        decision_specs.append(
            DecisionSpec(
                name=f"req_{index + 1:03d}_priority",
                kind="choice",
                options=_priority_options(),
                default=spec_draft.priority,
            )
        )
    decision_applied: dict[str, AppliedDecision] = {}
    decision_result = (
        run_decision(
            decision_settings,
            context.model_clients,
            "spec_type_priority_review",
            {
                "requirements": [
                    {
                        "ref": spec_draft.ref,
                        "title": spec_draft.title,
                        "statement": spec_draft.statement,
                        "llm_type": spec_draft.type,
                        "llm_priority": spec_draft.priority,
                        "acceptance_criteria": spec_draft.acceptance_criteria,
                    }
                    for spec_draft in draft.requirements
                ],
                "scope": draft.scope,
                "out_of_scope": draft.out_of_scope,
            },
            decision_specs,
            providers=decision_providers,
        )
        if decision_specs
        else None
    )
    if decision_result is not None:
        policy = confidence_policy(decision_settings)
        for spec in decision_specs:
            decision_applied[spec.name] = apply_confidence_policy(
                decision_result, spec, spec.default, policy
            )
        for index, spec_draft in enumerate(draft.requirements):
            type_choice = decision_applied.get(f"req_{index + 1:03d}_type")
            if type_choice is not None and type_choice.is_applied:
                spec_draft.type = next(
                    (kind for kind in RequirementType if kind == type_choice.chosen),
                    spec_draft.type,
                )
            priority_choice = decision_applied.get(f"req_{index + 1:03d}_priority")
            if (
                priority_choice is not None
                and priority_choice.is_applied
                and isinstance(priority_choice.chosen, str)
                and ListedKey(priority_choice.chosen) in _priority_values()
            ):
                spec_draft.priority = ListedKey(priority_choice.chosen)
        log_decision(
            node_ids.REQUIREMENT_ENGINEER,
            "spec_type_priority_review",
            decision_result,
            list(decision_applied.values()),
            f"{decision_result.provider} reviewed type/priority of "
            f"{len(draft.requirements)} requirement(s)",
        )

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
