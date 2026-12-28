"""The intent router: reads the messages of the user and decides which node does the work they ask
for, with the directive for it."""

import structlog

from khoailanggraph.modules.workflow.application.ports import (
    EntryReader,
)
from khoailanggraph.modules.workflow.application.run_context import (
    ResearchSources,
    RunContext,
    ThreadMessages,
    WorkflowVersion,
)
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.project_holdings import (
    ProjectHoldings,
    StageKey,
    read_project,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
    definition_of_run,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
    project_items,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    ask_model,
    directive_sink,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.intent_router_output import (
    IntentDirectiveOutput,
    intent_directive_output_for,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_sources import (
    new_pages,
)
from khoailanggraph.modules.workflow.requirements_graph.routing.router_targets import router_targets
from khoailanggraph.modules.workflow.requirements_graph.step.decision_ledger import (
    ledger_lines,
    ledger_of,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
    safe_reading_node,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    AskingLoop,
    hand_in_after_asking,
    works_with_tools,
)
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.agents.context import EMPTY_INPUT, SectionText
from khoailanggraph.shared.agents.model_client import ModelClient
from khoailanggraph.shared.files.prompt_files import load_text
from khoailanggraph.shared.kernel.directive_item_role import DirectiveItemRole
from khoailanggraph.shared.kernel.directive_kind import DirectiveKind
from khoailanggraph.shared.kernel.directive_source import DirectiveSource
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind

logger = structlog.get_logger(__name__)

# The task of the router when it works with tools: it may read the decisions of the user and ask.
ROUTE_WITH_TOOLS_TASK = load_text(GRAPH_PACKAGE, "_intent_route_with_tools", 1)


# The steps that can start a walk, in the order of the work, each with the artifact it reads and the
# kind of item that the artifact must hold for it (none: the artifact itself is enough).
_WORK_ORDER: tuple[tuple[NodeId, tuple[ArtifactKind, ItemKind | None] | None], ...] = (
    (node_ids.PLANNER, None),
    (node_ids.CORPUS_BUILDER, (kinds.ELICITATION_PLAN, None)),
    (node_ids.PERSONA_GENERATOR, (kinds.RESEARCH_CORPUS, kinds.STAKEHOLDER_OBSERVATION)),
    (node_ids.INTERVIEWER, (kinds.PERSONA_CATALOG, kinds.PERSONA)),
    (node_ids.ANALYST, (kinds.INTERVIEW_TRANSCRIPT, None)),
    (node_ids.REQUIREMENT_ENGINEER, (kinds.REQUIREMENTS_ANALYSIS, kinds.ANALYZED_REQUIREMENT)),
    (node_ids.BACKLOG_MANAGER, (kinds.REQUIREMENT_SPECIFICATION, kinds.SPEC_REQUIREMENT)),
)


def _reachable_target(target: str, entries: EntryReader, project_id: str) -> str:
    """The step the router sends the message to: the one it chose when the project holds what that
    step reads, and otherwise the nearest step before it that can make what is missing. A new
    project holds nothing, so any choice leads to the planner."""
    names: list[str] = [name for name, _needs in _WORK_ORDER]
    if target not in names:
        return target
    index = names.index(target)
    while (needs := _WORK_ORDER[index][1]) is not None and not _holds(entries, project_id, *needs):
        index -= 1
    return names[index]


def _holds(
    entries: EntryReader, project_id: str, artifact: ArtifactKind, kind: ItemKind | None
) -> bool:
    """The project has the artifact, with an item of `kind` in it when a kind is named."""
    if kind is None:
        return entries.read_artifact(project_id, artifact) is not None
    return bool(project_items(entries, project_id, artifact, kind))


def router_sections(
    holdings: ProjectHoldings, messages: str, thread: ThreadMessages, output_language: str
) -> dict[str, SectionText]:
    """What the prompt of the router reads in either way it runs: the messages, what came before
    them in `thread`, and what the project holds."""
    return {
        "output_language": output_language,
        "messages": messages,
        "history_summary": thread.history_summary or EMPTY_INPUT,
        "history": "\n".join(thread.history) or EMPTY_INPUT,
        **holdings.prompt_inputs(messages),
    }


def ask_router(
    client: ModelClient, sections: dict[str, SectionText], decisions: str
) -> IntentDirectiveOutput:
    """The step that the router chooses in one call, from its sections and what the user already
    decided (`decisions`, lines of the ledger)."""
    return ask_model(
        roles.INTENT_ROUTER,
        client,
        intent_directive_output_for(router_targets()),
        {**sections, "decisions": decisions or EMPTY_INPUT},
        SCHEMA_SAYS_ALL,
    )


# The short loop of the router: it reads what the user decided, may ask, and hands in its choice.
ROUTER_LOOP = AskingLoop(
    roles.INTENT_ROUTER, node_ids.INTENT_ROUTER, intent_directive_output_for(router_targets())
)


def _unread_uploads(step: ReadingStep, context: RunContext) -> list[str]:
    """The titles of the uploaded documents that are not in the corpus. Without a corpus there is
    nothing to tell: the first research reads every upload."""
    documents_tool = context.element(ResearchSources).uploaded_documents
    corpus = step.entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS)
    if documents_tool is None or corpus is None:
        return []
    held = of_kind(live_items(step.entries, corpus), kinds.SOURCE_DOCUMENT)
    return [str(page["title"]) for page in new_pages(documents_tool(step.project_id), held)]


@safe_reading_node(node_ids.INTENT_ROUTER)
def intent_router_node(  # noqa: D103 - older than the rule
    state: REState,
    context: RunContext,
    step: ReadingStep,
) -> REStateUpdate:
    run_config = step.run_config
    entries = step.entries
    thread = context.element(ThreadMessages)
    pending = [dict(entry) for entry in thread.pending]
    if not pending:
        msg = (
            "intent_router reached with no pending message; the executor "
            "must start a run with the message that begins it"
        )
        raise ValueError(msg)
    messages = "\n".join(
        f"{index}. {entry['content']}" for index, entry in enumerate(pending, start=1)
    )
    project = read_project(
        entries,
        step.project_id,
        stage=StageKey(state.get("current_stage") or ""),
        unread_uploads=_unread_uploads(step, context),
    )
    sections = router_sections(
        project.holdings, messages, thread, run_config.output_language.english_name
    )
    run_definition = definition_of_run(context.element(WorkflowVersion).number)
    if works_with_tools(run_definition, roles.INTENT_ROUTER):
        directive = hand_in_after_asking(
            context,
            step,
            run_definition,
            ROUTER_LOOP,
            {**sections, "task": ROUTE_WITH_TOOLS_TASK},
        )
    else:
        directive = ask_router(
            context.client_of(roles.INTENT_ROUTER),
            sections,
            ledger_lines(ledger_of(context) or []),
        )
    target = NodeId(_reachable_target(directive.target_node, entries, step.project_id))
    if target != directive.target_node:
        logger.warning("router target moved back", wanted=directive.target_node, to=target)
    directive_id = directive_sink(context).create_directive(
        context.run_id,
        DirectiveKind.INTENT,
        target_node=target,
        source=DirectiveSource.MESSAGE,
        iteration=int(state["iteration_count"]),
        instruction=directive.instruction,
        items=[
            {"item_id": project.item_ids[key], "role": DirectiveItemRole.ABOUT}
            for key in dict.fromkeys(directive.about)
            if key in project.item_ids
        ],
    )
    tell_user(context, step, directive)
    update: REStateUpdate = {"routed_target": target}
    # The first message is the idea itself. Its directive is kept with the run, but it is not an
    # instruction to rework a document: the steps after the plan would read it as one. A message
    # sent later in the same run is such an instruction.
    if state.get("first_run", False):
        update["first_run"] = False
    else:
        update["rework_directives"] = [directive_id]
    return update
