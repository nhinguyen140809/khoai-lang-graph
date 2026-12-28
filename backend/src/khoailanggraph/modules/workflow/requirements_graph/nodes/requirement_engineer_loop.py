"""The requirement engineer when it works with tools: it reads the analysis with its tools, writes
the requirements of the specification with their links, several in one call, and hands in the
frame of the specification to end its step once the specification holds a requirement. The
questions that it may ask come before the loop, as in one call."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.open_issues import (
    is_open_question,
)
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_views,
    title_chunks,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import live_items
from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import (
    ask_before_writing,
    review_for,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import set_summary
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import tell_user
from khoailanggraph.modules.workflow.requirements_graph.nodes.specification_frame import (
    SPECIFICATION_TITLE,
    close_resolved,
    frame_of,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.type_priority_review import (
    RequirementUnderReview,
    TypeAndPriority,
    reviewed_types_and_priorities,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    specification_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    NewSpecRequirement,
    SpecificationSubmission,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopDocument,
    RoleLoop,
    document_id,
    hand_in_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import (
    DraftKind,
    DraftRevision,
    drafts_with_fields,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from khoailanggraph.shared.files.prompt_files import load_text

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.node_calls.asking import AskFirst
    from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
    from khoailanggraph.modules.workflow.requirements_graph.step.state import (
        REState,
        REStateUpdate,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.shared.agents.context import SectionText

# The task of the engineer when it writes the specification with its tools.
SPEC_WRITE_WITH_TOOLS_TASK = load_text(GRAPH_PACKAGE, "_specification_write_with_tools", 1)

# The specification before its first requirement: the step creates it when the project has none,
# so that the requirements have a document to be written into, and fills the frame at hand-in.
# The kind of item that a specification must hold before the engineer may hand it in.
REQUIRED_KINDS = (kinds.SPEC_REQUIREMENT,)
_EMPTY_SPECIFICATION: Mapping[str, object] = {
    "purpose": "",
    "scope": "",
    "out_of_scope": [],
    "definitions": [],
}

# The list of the whole output of the engineer that holds the drafts of its requirements.
_REQUIREMENTS_LIST = "requirements"


def specification_drafts(revision: DraftRevision | None = None) -> tuple[DraftKind, ...]:
    """The kind of item that the engineer writes, with the closed fields of the specification
    output that are fields of its draft, and the revision that its drafts get before they are
    written."""
    requirement = DraftKind(
        kinds.SPEC_REQUIREMENT,
        NewSpecRequirement,
        {"derived_from": kinds.DERIVED_FROM, "depends_on": kinds.DEPENDS_ON},
        revision=revision,
    )
    return drafts_with_fields({_REQUIREMENTS_LIST: requirement}, specification_fields())


def specify_with_tools(
    state: REState,
    context: RunContext,
    step: StepContext,
    definition: WorkflowDefinition,
    asks: AskFirst,
) -> REStateUpdate:
    """The step of the engineer as a loop of tool calls, after the questions that it may ask."""
    analysis = live_items(
        step.entries, step.entries.read_artifact(step.project_id, kinds.REQUIREMENTS_ANALYSIS)
    )
    specification = step.entries.read_artifact(step.project_id, kinds.REQUIREMENT_SPECIFICATION)
    inputs: dict[str, SectionText] = {
        "output_language": step.run_config.output_language.english_name,
        "analysis": title_chunks(analysis),
        "open_questions": prompt_views([item for item in analysis if is_open_question(item)])
        or EMPTY_INPUT,
        "current_specification": title_chunks(live_items(step.entries, specification)),
        "directive": step.brief.instruction(
            step.brief.decisions(node_ids.CHECKPOINT_ANALYSIS),
            step.brief.decisions(node_ids.CHECKPOINT_SPEC),
        ),
    }
    asked = ask_before_writing(state, context, step, asks, inputs)
    if asked.waits:
        return asked.update
    frame = {} if specification is None else specification["content"]
    role_loop = RoleLoop(
        roles.REQUIREMENT_ENGINEER,
        node_ids.REQUIREMENT_ENGINEER,
        LoopDocument(kinds.REQUIREMENT_SPECIFICATION, SPECIFICATION_TITLE, _EMPTY_SPECIFICATION),
        specification_drafts(_type_priority_review(context, frame)),
        SpecificationSubmission,
        required_kinds=REQUIRED_KINDS,
        linked_documents=(kinds.REQUIREMENTS_ANALYSIS,),
    )
    submission = hand_in_with_tools(
        context, step, definition, role_loop, {**inputs, "task": SPEC_WRITE_WITH_TOOLS_TASK}
    )
    artifact_id = document_id(step, role_loop.document)
    step.changes.update_artifact_content(artifact_id, frame_of(submission))
    set_summary(step, artifact_id, submission.summary)
    close_resolved(step, analysis, submission.resolutions)
    tell_user(context, step, submission)
    return asked.update | review_for(state, node_ids.CHECKPOINT_SPEC, submission)


def _type_priority_review(context: RunContext, frame: Mapping[str, object]) -> DraftRevision:
    """The revision of the requirements of one call by the review of their type and priority, all
    in one review, which reads the scope of the specification as it stood when the step began: the
    engineer hands in the new scope only after its requirements."""
    out_of_scope = frame.get("out_of_scope")

    def revised(drafts: Sequence[ItemDraft]) -> list[ItemDraft]:
        requirements = [draft for draft in drafts if isinstance(draft, NewSpecRequirement)]
        if not requirements:
            return list(drafts)
        under_review = [
            RequirementUnderReview(
                draft.ref,
                draft.title,
                draft.statement,
                draft.acceptance_criteria,
                TypeAndPriority(draft.type, ListedKey(draft.priority)),
            )
            for draft in requirements
        ]
        chosen = reviewed_types_and_priorities(
            context,
            under_review,
            str(frame.get("scope") or ""),
            [str(entry) for entry in out_of_scope] if isinstance(out_of_scope, list) else [],
        )
        by_draft = {
            id(draft): draft.model_copy(update={"type": choice.type, "priority": choice.priority})
            for draft, choice in zip(requirements, chosen, strict=True)
        }
        return [by_draft.get(id(draft), draft) for draft in drafts]

    return revised
