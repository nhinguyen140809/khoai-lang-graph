"""The persona generator: builds every persona from the mined observations, and revises them after
a review. A definition that runs it with tools gives the step to its loop."""

import json
from collections.abc import Mapping, Sequence

from khoailanggraph.modules.artifacts.domain.content.faces import catalog_view_lines
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_views,
    title_chunks,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
    WorkflowDefinition,
    run_definition_of,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.stored_plan import (
    StoredPlan,
    stored_plan_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
    project_items,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import review_for
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.persona_generator_loop import (
    PersonaLoopRun,
    generate_personas_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.planner import (
    plan_terms,
    stop_prior_failure,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    persona_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
    GeneratorOutputV2,
    PersonaRevisionOutput,
    RevisedPersona,
    generator_output_for,
)
from khoailanggraph.modules.workflow.requirements_graph.personas.persona_checks import (
    check_groups,
    keep_grounded,
    persona_content,
)
from khoailanggraph.modules.workflow.requirements_graph.personas.persona_set import (
    CATALOG_TITLE,
    PersonaGrounds,
    catalog_frame,
    catalog_summary,
    interviews_to_hold,
)
from khoailanggraph.modules.workflow.requirements_graph.step.rework import DraftWriter
from khoailanggraph.modules.workflow.requirements_graph.step.single_artifacts import (
    write_single_artifact,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    ItemRef,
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
from khoailanggraph.shared.agents.context import EMPTY_INPUT, SectionText
from khoailanggraph.shared.files.prompt_files import load_text


@safe_node(node_ids.PERSONA_GENERATOR)
def persona_generator_node(
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    """The persona step (MAJ-EVAL step 2): ground every persona in evidence. When the project has
    personas, only those that the request touches are written again or removed.

    The clusters of the mined observations, the personas built on them, and
    every evidence quote are checked against the observation record: a quote
    that drifted from what was mined, or an observation key that does not
    exist, never enters the store.
    """
    if stop_prior_failure(state):
        return {}
    plan_record, _topics, stakeholder_types = plan_terms(step)
    observation_records = project_items(
        step.entries, step.project_id, kinds.RESEARCH_CORPUS, kinds.STAKEHOLDER_OBSERVATION
    )
    catalog_record = step.entries.read_artifact(step.project_id, kinds.PERSONA_CATALOG)
    grounds = PersonaGrounds(
        {record["key"]: record for record in observation_records},
        persona_aspect_list(
            None if plan_record is None else stored_plan_of(plan_record["content"]),
            run_definition_of(context),
        ),
        stakeholder_types,
        of_kind(live_items(step.entries, catalog_record), kinds.PERSONA),
    )
    inputs = {
        "output_language": step.run_config.output_language.english_name,
        "intent": state["initial_intent"],
        "plan": (
            json.dumps(plan_record["content"], ensure_ascii=False)
            if plan_record is not None
            else "(no plan; cover the intent's obvious stakeholder types)"
        ),
        "aspects": aspect_lines(grounds.aspects),
        "faces": "\n".join(catalog_view_lines()),
        "target_personas_num": str(step.run_config.parameters.target_personas_num),
    }
    run_definition = run_definition_of(context)
    if works_with_tools(run_definition, roles.PERSONA_GENERATOR):
        # The observations are read with the tools, a page at a time, so that the prompt does not
        # grow with the research of the project.
        sections: dict[str, SectionText] = {
            **inputs,
            "current_personas": title_chunks(grounds.current) or EMPTY_INPUT,
            # The decisions of the user come from the tools, so the directive holds only what the
            # user wrote at the review of the personas.
            "directive": step.brief.instruction(
                step.brief.user_words(node_ids.CHECKPOINT_PERSONAS)
            ),
            "task": PERSONAS_WRITE_WITH_TOOLS_TASK,
        }
        return generate_personas_with_tools(
            state, context, step, PersonaLoopRun(run_definition, grounds, sections)
        )
    return _generate_personas(state, context, step, grounds, inputs)


def _generate_personas(
    state: REState,
    context: RunContext,
    step: StepContext,
    grounds: PersonaGrounds,
    inputs: Mapping[str, str],
) -> REStateUpdate:
    """The persona step as one call that returns every persona to write."""
    current_keys = [item["key"] for item in grounds.current]
    known_observations = grounds.observations
    draft: GeneratorOutputV2 | PersonaRevisionOutput = invoke(
        roles.PERSONA_GENERATOR,
        context,
        generator_output_for(
            sorted(known_observations),
            [entry["key"] for entry in grounds.aspects],
            current_keys,
        ),
        {
            **inputs,
            "observations": (
                prompt_views(list(known_observations.values()))
                or "(none mined; fall back to the intent)"
            ),
            "current_personas": prompt_views(grounds.current) or "(none yet)",
            "decisions": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_PERSONAS))
            or EMPTY_INPUT,
            "task": PERSONAS_REVISE_TASK if grounds.current else PERSONAS_WRITE_TASK,
        },
        persona_fields(grounds.stakeholder_types),
    )

    check_groups(draft, known_observations)

    removes = draft.removes if isinstance(draft, PersonaRevisionOutput) else []
    catalog = write_single_artifact(
        step,
        step.project_id,
        kinds.PERSONA_CATALOG,
        title=CATALOG_TITLE,
        content=catalog_frame(draft),
    )
    drafts = DraftWriter(step.changes, catalog["artifact_id"], grounds.current, {})
    personas: list[ItemRef] = []
    gone = set(removes)
    for persona_draft in draft.personas:
        if not keep_grounded(persona_draft, known_observations):
            continue
        content = persona_content(persona_draft, grounds.aspects)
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
    for entry in grounds.current:
        if entry["key"] in removes:
            step.changes.drop_item(entry["item_id"])
    tell_user(context, step, draft)
    kept = [entry for entry in grounds.current if entry["key"] not in gone]
    if not kept and not personas:
        msg = "no persona is left: each has a type outside the plan or cites unknown observations"
        raise ValueError(msg)
    step.changes.set_artifact_summary(
        catalog["artifact_id"], catalog_summary(len(kept) + len(personas), len(known_observations))
    )
    held = interviews_to_hold(step.entries, step.project_id, kept, adds=bool(personas))
    return held | review_for(state, node_ids.CHECKPOINT_PERSONAS, draft)


PERSONAS_WRITE_TASK = load_text(GRAPH_PACKAGE, "_personas_write", 1)

PERSONAS_REVISE_TASK = load_text(GRAPH_PACKAGE, "_personas_revise", 1)

PERSONAS_WRITE_WITH_TOOLS_TASK = load_text(GRAPH_PACKAGE, "_personas_write_with_tools", 1)


def persona_aspect_list(
    plan: StoredPlan | None, definition: WorkflowDefinition
) -> list[dict[str, str]]:
    """The aspects every persona is scored on: the ones that `definition` defines (the first
    tier), then the ones that the plan proposes for the project (the second tier), without a
    repeated key."""
    aspects = [
        {**{name: str(value) for name, value in aspect.items()}, "tier": "system"}
        for aspect in definition.documents.persona_aspects()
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
