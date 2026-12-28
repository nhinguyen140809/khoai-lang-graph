"""The backlog manager when it works with tools: it reads the specification with its tools, writes
the epics and user stories of the backlog with their links, several in one call, and hands in the
frame of the backlog to end its step once the backlog holds an item."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import DeliveryStatus
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import title_chunks
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import live_items
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import set_summary
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import tell_user
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    BacklogSubmission,
    NewBacklogItem,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopDocument,
    RoleLoop,
    document_id,
    hand_in_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.write_tools import DraftKind
from khoailanggraph.shared.files.prompt_files import load_text

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.state import REStateUpdate
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.shared.agents.context import SectionText

# The title of the backlog that the step creates when the project has none.
BACKLOG_TITLE = "User stories"

# The task of the backlog manager when it writes the backlog with its tools.
BACKLOG_WRITE_WITH_TOOLS_TASK = load_text(GRAPH_PACKAGE, "_backlog_write_with_tools", 1)

# The backlog before its first item: the step creates it when the project has none, so that the
# items have a document to be written into, and fills the frame at hand-in.
# The kind of item that a backlog must hold before the backlog manager may hand it in.
REQUIRED_KINDS = (kinds.BACKLOG_ITEM,)
_EMPTY_BACKLOG: Mapping[str, object] = {
    "product_goal": "",
    "prioritization_notes": None,
    "definition_of_done": [],
}


def backlog_drafts() -> tuple[DraftKind, ...]:
    """The kind of item that the backlog manager writes. A story already in flight keeps the
    state it reached: a rework changes its words, not how far the team has got with it."""
    return (
        DraftKind(
            kinds.BACKLOG_ITEM,
            NewBacklogItem,
            {"derived_from": kinds.DERIVED_FROM, "depends_on": kinds.DEPENDS_ON},
            kept_fields={"delivery_status": DeliveryStatus.TODO},
        ),
    )


def backlog_frame(submission: BacklogSubmission) -> dict[str, object]:
    """The content of the backlog that the submission hands in: the frame around its items."""
    return {
        "product_goal": submission.product_goal,
        "prioritization_notes": submission.prioritization_notes,
        "definition_of_done": list(submission.definition_of_done),
    }


def manage_backlog_with_tools(
    context: RunContext, step: StepContext, definition: WorkflowDefinition
) -> REStateUpdate:
    """The step of the backlog manager as a loop of tool calls."""
    specification = step.entries.read_artifact(step.project_id, kinds.REQUIREMENT_SPECIFICATION)
    backlog = step.entries.read_artifact(step.project_id, kinds.PRODUCT_BACKLOG)
    sections: dict[str, SectionText] = {
        "output_language": step.run_config.output_language.english_name,
        "specification": title_chunks(live_items(step.entries, specification)),
        "current_backlog": title_chunks(live_items(step.entries, backlog)),
        "directive": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_SPEC)),
        "task": BACKLOG_WRITE_WITH_TOOLS_TASK,
    }
    role_loop = RoleLoop(
        roles.BACKLOG_MANAGER,
        node_ids.BACKLOG_MANAGER,
        LoopDocument(kinds.PRODUCT_BACKLOG, BACKLOG_TITLE, _EMPTY_BACKLOG),
        backlog_drafts(),
        BacklogSubmission,
        required_kinds=REQUIRED_KINDS,
        linked_documents=(kinds.REQUIREMENT_SPECIFICATION,),
    )
    submission = hand_in_with_tools(context, step, definition, role_loop, sections)
    artifact_id = document_id(step, role_loop.document)
    step.changes.update_artifact_content(artifact_id, backlog_frame(submission))
    set_summary(step, artifact_id, submission.summary)
    tell_user(context, step, submission)
    return {}
