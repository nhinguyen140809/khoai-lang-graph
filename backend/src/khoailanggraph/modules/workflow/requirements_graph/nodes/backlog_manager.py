"""The backlog manager: writes the epics and stories of the product backlog from the
specification."""

from khoailanggraph.modules.artifacts.domain.content.items import BacklogItemContent, DeliveryStatus
from khoailanggraph.modules.workflow.application.run_context import RunContext, WorkflowVersion
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_views,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as definition,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import (
    Known,
    link_each,
    set_summary,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.backlog_manager_loop import (
    BACKLOG_TITLE,
    backlog_frame,
    manage_backlog_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    BacklogOutput,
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
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import works_with_tools
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.agents.context import EMPTY_INPUT


@safe_node(node_ids.BACKLOG_MANAGER)
def backlog_manager_node(  # noqa: D103, PLR0914 - older than the rule
    _state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    run_definition = definition.definition_of_run(context.element(WorkflowVersion).number)
    if works_with_tools(run_definition, roles.BACKLOG_MANAGER):
        return manage_backlog_with_tools(context, step, run_definition)
    run_config = step.run_config
    entries = step.entries
    spec_record = entries.read_artifact(step.project_id, kinds.REQUIREMENT_SPECIFICATION)
    spec_items = live_items(entries, spec_record)
    spec_lines = prompt_views(spec_items) if spec_items else EMPTY_INPUT

    backlog_record = entries.read_artifact(step.project_id, kinds.PRODUCT_BACKLOG)
    current_items = live_items(entries, backlog_record)
    current_lines = prompt_views(current_items) if current_items else "(empty)"

    draft: BacklogOutput = invoke(
        roles.BACKLOG_MANAGER,
        context,
        BacklogOutput,
        {
            "output_language": run_config.output_language.english_name,
            "specification": spec_lines,
            "current_backlog": current_lines,
            "directive": step.brief.instruction(step.brief.decisions(node_ids.CHECKPOINT_SPEC)),
        },
        SCHEMA_SAYS_ALL,
    )

    known: Known = {
        entry["key"]: {
            "item_id": entry["item_id"],
            "kind": entry["kind"],
            "key": entry["key"],
            "version": entry["version"],
        }
        for entry in spec_items
    }

    if backlog_record is not None:
        ref = step.changes.update_artifact_content(
            backlog_record["artifact_id"], dict(backlog_record["content"]) | backlog_frame(draft)
        )
        artifact_id: str = str(ref["artifact_id"])
        set_summary(step, artifact_id, draft.summary)
    else:
        created = step.changes.create_artifact(
            step.project_id,
            kinds.PRODUCT_BACKLOG,
            title=BACKLOG_TITLE,
            content=backlog_frame(draft),
            summary=draft.summary,
        )
        artifact_id = str(created["artifact_id"])

    written: list[ItemRef] = []
    drafts = DraftWriter(step.changes, artifact_id, current_items, known)
    for draft_item in draft.items:
        content = draft_item.model_dump(
            mode="json",
            exclude={"ref", "supersedes", "derived_from", "depends_on"},
        )
        existing = drafts.written_again(
            kinds.BACKLOG_ITEM, str(draft_item.ref), draft_item.title, draft_item.supersedes
        )
        # A story already in flight keeps the state it reached: a rework changes its words, not
        # how far the team has got with it.
        content["delivery_status"] = (
            content_of(existing, BacklogItemContent).delivery_status
            if existing is not None
            else DeliveryStatus.TODO
        )
        item = drafts.write(
            kinds.BACKLOG_ITEM,
            content,
            ref=str(draft_item.ref),
            supersedes=draft_item.supersedes,
        )
        written.append(item)
        link_each(step, str(item["item_id"]), kinds.DERIVED_FROM, known, draft_item.derived_from)
    for draft_item, item in zip(draft.items, written, strict=True):
        link_each(step, str(item["item_id"]), kinds.DEPENDS_ON, known, draft_item.depends_on)

    tell_user(context, step, draft)
    return {}
