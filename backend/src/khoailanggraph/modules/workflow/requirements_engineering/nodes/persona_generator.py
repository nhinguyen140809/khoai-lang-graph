"""The persona generator: builds every persona from the mined observations, after the questions it
may ask, and revises them after a review."""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from khoailanggraph.modules.artifacts.domain.content.faces import catalog_view_lines
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_engineering import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_engineering import (
    kinds,
    node_ids,
)
from khoailanggraph.modules.workflow.requirements_engineering.closed_fields import (
    persona_fields,
)
from khoailanggraph.modules.workflow.requirements_engineering.definition import (
    GRAPH_PACKAGE,
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_engineering.live_items import (
    live_items,
    of_kind,
    project_items,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.asking import (
    AskFirst,
    ask_before_writing,
    review_for,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.model_calls import (
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.planner import (
    plan_terms,
    stop_prior_failure,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.stored_plan import (
    StoredPlan,
    stored_plan_of,
)
from khoailanggraph.modules.workflow.requirements_engineering.persona_outputs import (
    GeneratorOutputV2,
    PersonaRevisionOutput,
    RevisedPersona,
    generator_output_for,
)
from khoailanggraph.modules.workflow.requirements_engineering.persona_set import interviews_to_hold
from khoailanggraph.modules.workflow.requirements_engineering.personas import (
    check_groups,
    keep_grounded,
    persona_content,
)
from khoailanggraph.modules.workflow.requirements_engineering.review_outputs import (
    PersonaQuestionsOutput,
)
from khoailanggraph.modules.workflow.requirements_engineering.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_engineering.single_artifacts import (
    write_single_artifact,
)
from khoailanggraph.modules.workflow.requirements_engineering.state import (
    ItemRef,
    REState,
)
from khoailanggraph.modules.workflow.requirements_engineering.step import (
    StepContext,
    safe_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.views import (
    prompt_views,
)
from khoailanggraph.shared.prompt_files import load_text


@safe_node(node_ids.PERSONA_GENERATOR)
def persona_generator_node(  # noqa: PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> dict[str, Any]:
    """The persona step (MAJ-EVAL step 2): ground every persona in evidence. When the project has
    personas, only those that the request touches are written again or removed.

    The clusters of the mined observations, the personas built on them, and
    every evidence quote are checked against the observation record — a quote
    that drifted from what was mined, or an observation key that does not
    exist, fails the run instead of entering the store.
    """
    if stop_prior_failure(state):
        return {}
    run_config = step.run_config
    entries = step.entries
    plan_record, _topics, stakeholder_types = plan_terms(step)

    observation_records = project_items(
        entries, step.project_id, kinds.RESEARCH_CORPUS, kinds.STAKEHOLDER_OBSERVATION
    )
    known_observations = {record["key"]: record for record in observation_records}
    observations_lines = (
        prompt_views(observation_records) or "(none mined; fall back to the intent)"
    )

    aspects = persona_aspect_list(
        None if plan_record is None else stored_plan_of(plan_record["content"])
    )
    catalog_record = entries.read_artifact(step.project_id, kinds.PERSONA_CATALOG)
    current = of_kind(live_items(entries, catalog_record), kinds.PERSONA)
    inputs = {
        "output_language": run_config.output_language.english_name,
        "intent": state["initial_intent"],
        "plan": (
            json.dumps(plan_record["content"], ensure_ascii=False)
            if plan_record is not None
            else "(no plan; cover the intent's obvious stakeholder types)"
        ),
        "observations": observations_lines,
        "aspects": aspect_lines(aspects),
        "faces": "\n".join(catalog_view_lines()),
        "target_personas_num": str(run_config.parameters.target_personas_num),
        "current_personas": prompt_views(current) or "(none yet)",
        "decisions": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_PERSONAS))
        or "(none)",
    }
    asked = ask_before_writing(state, context, step, PERSONAS_ASK, inputs)
    if asked.waits:
        return {**asked.update, "current_stage": "persona_generation"}
    current_keys = [item["key"] for item in current]
    draft: GeneratorOutputV2 | PersonaRevisionOutput = invoke(
        roles.PERSONA_GENERATOR,
        context,
        generator_output_for(
            sorted(known_observations),
            [entry["key"] for entry in aspects],
            current_keys,
        ),
        {**inputs, "task": PERSONAS_REVISE_TASK if current else PERSONAS_WRITE_TASK},
        persona_fields(stakeholder_types),
    )

    check_groups(draft, known_observations)

    removes = draft.removes if isinstance(draft, PersonaRevisionOutput) else []
    catalog = write_single_artifact(
        step,
        step.project_id,
        kinds.PERSONA_CATALOG,
        title="Interviewees",
        content={
            "selection_rationale": draft.selection_rationale,
            "stakeholder_groups": [
                group.model_dump(mode="json", exclude={"ref"}) for group in draft.stakeholder_groups
            ],
            "uncovered_stakeholder_types": draft.uncovered_stakeholder_types,
        },
    )
    drafts = DraftWriter(step.changes, catalog["artifact_id"], current, {})
    personas: list[ItemRef] = []
    gone = set(removes)
    for persona_draft in draft.personas:
        if not keep_grounded(persona_draft, known_observations):
            continue
        content = persona_content(persona_draft, aspects)
        replaced = persona_draft.supersedes if isinstance(persona_draft, RevisedPersona) else []
        gone.update(replaced)
        item = drafts.add(kinds.PERSONA, content, ref=persona_draft.ref, supersedes=replaced)
        personas.append(item)
        for key in persona_draft.grounded_in:
            step.changes.add_link(
                source_id=item["item_id"],
                target_id=known_observations[key]["item_id"],
                link_type=kinds.GROUNDED_IN,
            )
    for entry in current:
        if entry["key"] in removes:
            step.changes.mark_item_superseded(entry["item_id"])
    tell_user(context, step, draft)
    kept = [entry for entry in current if entry["key"] not in gone]
    if not kept and not personas:
        msg = "no persona is left: each has a type outside the plan or cites unknown observations"
        raise ValueError(msg)
    step.changes.set_artifact_summary(
        catalog["artifact_id"],
        f"{len(kept) + len(personas)} personas, "
        f"grounded in {len(observation_records)} observations",
    )
    return {
        **interviews_to_hold(entries, step.project_id, kept, adds=bool(personas)),
        "current_stage": "persona_generation",
        **asked.update,
        **review_for(state, node_ids.CHECKPOINT_PERSONAS, draft),
    }


PERSONAS_ASK_TASK = load_text(GRAPH_PACKAGE, "_personas_questions", 1)

PERSONAS_WRITE_TASK = load_text(GRAPH_PACKAGE, "_personas_write", 1)

PERSONAS_REVISE_TASK = load_text(GRAPH_PACKAGE, "_personas_revise", 1)

PERSONAS_ASK = AskFirst(
    roles.PERSONA_GENERATOR, node_ids.ASK_PERSONAS, PersonaQuestionsOutput, PERSONAS_ASK_TASK
)


def persona_aspect_list(plan: StoredPlan | None) -> list[dict[str, str]]:
    """The aspects every persona is scored on: the ones the system defines (the first tier), then
    the ones that the plan proposes for the project (the second tier), without a repeated key."""
    aspects = [
        {**{name: str(value) for name, value in aspect.items()}, "tier": "system"}
        for aspect in latest_definition().documents.persona_aspects()
    ]
    taken = {entry["key"] for entry in aspects}
    for entry in [] if plan is None else plan.get("persona_aspects", []):
        if entry["key"] not in taken:
            taken.add(entry["key"])
            aspects.append(
                {
                    "key": entry["key"],
                    "title": entry["title"],
                    "description": entry["description"],
                    "low": entry["low"],
                    "high": entry["high"],
                    "tier": "plan",
                }
            )
    return aspects


def aspect_lines(aspects: Sequence[Mapping[str, str]]) -> str:
    """The aspects as the persona generator reads them, one line each."""
    return "\n".join(
        f"- {entry['key']} ({entry['tier']}): {entry['title']}. {entry['description']} "
        f"1 means: {entry['low']}. 5 means: {entry['high']}."
        for entry in aspects
    )
