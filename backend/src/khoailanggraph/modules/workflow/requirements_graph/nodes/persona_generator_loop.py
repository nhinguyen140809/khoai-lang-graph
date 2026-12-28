"""The persona generator when it works with tools: it reads what the user decided and asks when it
must, writes each persona with its links to the observations it is built on, one call each, and
hands in what is said about the set to end its step.

A persona is written only when it cites the mined record word for word, and the hand-in is refused
while the step would leave no persona, so that the model corrects the call instead of failing the
step."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import review_for
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import tell_user
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    persona_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.persona_outputs import (
    PersonaDraft,
    PersonaSubmission,
    persona_draft_for,
    persona_submission_for,
)
from khoailanggraph.modules.workflow.requirements_graph.personas.persona_checks import (
    check_persona_grounding,
    persona_content,
)
from khoailanggraph.modules.workflow.requirements_graph.personas.persona_set import (
    CATALOG_TITLE,
    catalog_frame,
    catalog_summary,
    interviews_to_hold,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import (
    DraftCheck,
    DraftKind,
    ItemContentOf,
    drafts_with_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopDocument,
    RoleLoop,
    document_id,
    hand_in_with_tools,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
    from khoailanggraph.modules.workflow.requirements_graph.personas.persona_set import (
        PersonaGrounds,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REState,
        REStateUpdate,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.shared.agents.context import SectionText

# The catalog before its first persona: the step creates it when the project has none, so that
# the personas have a document to be written into, and fills the frame at hand-in.
_EMPTY_CATALOG: Mapping[str, object] = {
    "selection_rationale": "",
    "stakeholder_groups": [],
    "uncovered_stakeholder_types": [],
}

# The list of the whole output of the generator that holds the drafts of its personas.
_PERSONAS_LIST = "personas"


@dataclass(frozen=True)
class PersonaLoopRun:
    """What the loop of one step is run on: the definition of the run, what the personas are built
    on, and the sections of the prompt."""

    definition: WorkflowDefinition
    grounds: PersonaGrounds
    sections: Mapping[str, SectionText]


# The kind of item that a persona catalog must hold before the generator may hand it in.
REQUIRED_KINDS = (kinds.PERSONA,)


def generate_personas_with_tools(
    state: REState, context: RunContext, step: StepContext, loop_run: PersonaLoopRun
) -> REStateUpdate:
    """The step of the persona generator as a loop of tool calls."""
    grounds = loop_run.grounds
    current_keys = [item["key"] for item in grounds.current]
    observation_keys = sorted(grounds.observations)
    role_loop = RoleLoop(
        roles.PERSONA_GENERATOR,
        node_ids.PERSONA_GENERATOR,
        LoopDocument(kinds.PERSONA_CATALOG, CATALOG_TITLE, _EMPTY_CATALOG),
        persona_drafts(grounds, current_keys),
        persona_submission_for(observation_keys, grounds.stakeholder_types),
        required_kinds=REQUIRED_KINDS,
        linked_documents=(kinds.RESEARCH_CORPUS,),
    )
    submission: PersonaSubmission = hand_in_with_tools(
        context, step, loop_run.definition, role_loop, loop_run.sections
    )
    left = personas_left(step, current_keys)
    artifact_id = document_id(step, role_loop.document)
    step.changes.update_artifact_content(artifact_id, catalog_frame(submission))
    step.changes.set_artifact_summary(
        artifact_id, catalog_summary(len(left), len(grounds.observations))
    )
    tell_user(context, step, submission)
    summary = step.changes.summary()
    kept = [entry for entry in grounds.current if entry["key"] in left]
    adds = bool(summary.added or summary.changed)
    held = interviews_to_hold(step.entries, step.project_id, kept, adds=adds)
    return held | review_for(state, node_ids.CHECKPOINT_PERSONAS, submission)


def persona_drafts(grounds: PersonaGrounds, current_keys: Sequence[str]) -> tuple[DraftKind, ...]:
    """The kind of item that the generator writes: a persona whose keys are those of the grounds,
    with the types of the plan as its closed field. A persona is written only when its evidence
    is the mined record word for word, and its item holds its face as far as the catalog of the
    faces holds it and its scores with the titles of the aspects."""
    persona = DraftKind(
        kinds.PERSONA,
        persona_draft_for(
            sorted(grounds.observations),
            [entry["key"] for entry in grounds.aspects],
            current_keys,
        ),
        {"grounded_in": kinds.GROUNDED_IN},
        check=_grounded(grounds.observations),
        item_content=_persona_item(grounds.aspects),
    )
    return drafts_with_fields({_PERSONAS_LIST: persona}, persona_fields(grounds.stakeholder_types))


def personas_left(step: StepContext, current_keys: Sequence[str]) -> set[str]:
    """The keys of the personas that the catalog holds after the changes of the step so far."""
    summary = step.changes.summary()
    gone = {*summary.superseded, *summary.deleted}
    return {*summary.added, *summary.changed} | {key for key in current_keys if key not in gone}


def _grounded(observations: dict[str, ItemRecord]) -> DraftCheck:
    """The check that a persona cites the mined observations word for word. A persona that does
    not is refused with what differs, so that the model writes it again."""

    def check(draft: ItemDraft) -> None:
        try:
            check_persona_grounding(_persona(draft), observations)
        except ValueError as error:
            raise ToolError(ToolErrorCode.INVALID_ARGUMENT, str(error)) from error

    return check


def _persona_item(aspects: Sequence[Mapping[str, str]]) -> ItemContentOf:
    """The content of the item of a persona draft."""
    return lambda draft: persona_content(_persona(draft), aspects)


def _persona(draft: ItemDraft) -> PersonaDraft:
    if not isinstance(draft, PersonaDraft):
        msg = f"a persona was drafted as {type(draft).__name__}"
        raise TypeError(msg)
    return draft
