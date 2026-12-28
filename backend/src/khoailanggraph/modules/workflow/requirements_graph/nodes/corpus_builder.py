"""The corpus builder: searches the web and the uploads of the project for the documents that the
research reads, and keeps the source documents it chose."""

import json
from collections.abc import Mapping, Sequence

import structlog

from khoailanggraph.modules.workflow.application.ports import (
    ArtifactRecord,
    Search,
)
from khoailanggraph.modules.workflow.application.run_context import (
    ResearchSources,
    RunContext,
)
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    summary_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    run_definition_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.corpus_builder_loop import (
    CorpusSearch,
    build_corpus_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.planner import (
    plan_terms,
    stop_prior_failure,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    corpus_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    CorpusBuilderOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.research import (
    corpus_search,
    page_grading,
    plan_queries,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_sources import (
    CORPUS_TITLE,
    best_pages,
    corpus_summary,
    new_pages,
    origin_of,
    with_every_upload,
)
from khoailanggraph.modules.workflow.requirements_graph.step.refs import artifact_ref
from khoailanggraph.modules.workflow.requirements_graph.step.single_artifacts import (
    write_single_artifact,
)
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
    StepContext,
    safe_node,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    step_notes,
    works_with_tools,
)
from khoailanggraph.shared.agents.chat_messages import AssistantMessage, ChatMessage
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from khoailanggraph.shared.agents.middleware.replay import (
    decode_assistant_message,
    encode_assistant_message,
    replayed_call,
)
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.search.contract import SearchOptions, SearchResult

logger = structlog.get_logger(__name__)

# What tells the kept calls of the corpus builder apart, besides the loop of its search.
GRADING_CALL = "page_grading"
WEB_SEARCH_CALL = "web_search"
SEARCH_OPTIONS = "options"
# The fields of a kept search result.
HITS_FIELD = "hits"
FAILED_FIELD = "failed"


def search_setup(
    state: REState, context: RunContext, step: ReadingStep, search: Search
) -> corpus_search.SearchSetup:
    """What stands behind the search of the corpus builder in a step: the search and the grading
    of the pages, each kept for a rerun of the step, and the notes of the step."""
    limits = context.element(AgentSettings)
    idea = str(state["initial_intent"])
    client = context.client_of(roles.CORPUS_BUILDER)
    calls = context.kept_calls

    def grade_with(messages: list[ChatMessage]) -> AssistantMessage:
        def asked() -> AssistantMessage:
            return client.turn(messages, [page_grading.PageLabels], ReasoningMode.OFF)

        parts = {GRADING_CALL: [message.text for message in messages]}
        return replayed_call(
            calls, parts, asked, encode_assistant_message, decode_assistant_message
        )

    def kept_search(
        queries: Sequence[str], options: SearchOptions | None = None, /
    ) -> SearchResult:
        def searched() -> SearchResult:
            return search(queries, options)

        parts = {WEB_SEARCH_CALL: list(queries), SEARCH_OPTIONS: options}
        return replayed_call(calls, parts, searched, _encode_search, _decode_search)

    def grade(query: str, pages: Sequence[Mapping[str, object]]) -> list[page_grading.Voice]:
        return page_grading.voices_of(grade_with, idea, query, pages, limits)

    return corpus_search.SearchSetup(
        kept_search,
        limits,
        notes=step_notes(step),
        grade=grade,
        kept_calls=calls,
    )


def _encode_search(result: SearchResult) -> str:
    return json.dumps(
        {HITS_FIELD: result.hits, FAILED_FIELD: list(result.failed)}, ensure_ascii=False
    )


def _decode_search(text: str) -> SearchResult:
    fields = json.loads(text)
    return SearchResult(hits=list(fields[HITS_FIELD]), failed=tuple(fields[FAILED_FIELD]))


def _plan_json(plan_record: ArtifactRecord | None) -> str:
    """The elicitation plan as the search reads it, or what to cover without one."""
    if plan_record is None:
        return "(no plan; cover the intent's obvious stakeholder types)"
    return json.dumps(plan_record["content"], ensure_ascii=False)


@safe_node(node_ids.CORPUS_BUILDER)
def corpus_builder_node(
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    """The corpus step (MAJ-EVAL): search the world, keep what carries voices.

    With tools, one loop searches and keeps the pages it chooses by their ids; otherwise the agent
    searches on its own, then one structured call curates the pages it found. A corpus that exists
    only grows: the agent searches for what it lacks, or not at all.
    """
    if stop_prior_failure(state):
        return {}
    entries = step.entries
    plan_record, _, _ = plan_terms(step)
    corpus_record = entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS)
    held = of_kind(live_items(entries, corpus_record), kinds.SOURCE_DOCUMENT)
    research = context.element(ResearchSources)
    documents_tool = research.uploaded_documents
    uploaded = documents_tool(str(step.project_id)) if documents_tool is not None else []
    search_brief = corpus_search.SearchBrief(
        str(state["initial_intent"]),
        _plan_json(plan_record),
        int(step.run_config.parameters.target_sources_num),
        step.run_config.output_language.english_name,
    )
    work = CorpusSearch(
        search_brief,
        held,
        summary_lines(held, ("title", "source_type", "relevance_reason")),
        new_pages(uploaded, held),
        step.brief.instruction(),
    )
    setup = search_setup(state, context, step, research.search)
    run_definition = run_definition_of(context)
    if works_with_tools(run_definition, roles.CORPUS_BUILDER):
        built = build_corpus_with_tools(context, step, run_definition, setup, work)
        return {"research_corpus": built}
    return _search_then_curate(state, context, step, setup, work)


def _search_then_curate(  # noqa: PLR0914 - older than the rule, moved out of the node
    state: REState,
    context: RunContext,
    step: StepContext,
    setup: corpus_search.SearchSetup,
    work: CorpusSearch,
) -> REStateUpdate:
    """The corpus of a role without tools: the agent searches on its own, then one structured
    call curates the pages it found."""
    _, topics, stakeholder_types = plan_terms(step)
    corpus_record = step.entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS)
    held, uploaded, wanted = work.held, work.uploads, work.brief.target
    brief = corpus_search.task_messages(work.brief, held=work.held_lines, request=work.request)
    client = context.client_of(roles.CORPUS_BUILDER)
    found = corpus_search.run_search_loop(client, setup, brief)
    if not found and not held:
        # The agent never called the tool: the queries of the plan still find some documents.
        queries = plan_queries.research_queries(topics, stakeholder_types, state["initial_intent"])
        found = list(context.element(ResearchSources).search(queries).hits)
    hits = [*uploaded, *new_pages(found, held)]
    if corpus_record is not None and held and not hits:
        return {"research_corpus": artifact_ref(corpus_record)}
    known_urls = {str(hit.get("url", "")) for hit in hits}

    draft: CorpusBuilderOutput = invoke(
        roles.CORPUS_BUILDER,
        context,
        CorpusBuilderOutput,
        {
            "output_language": work.brief.output_language,
            "intent": state["initial_intent"],
            "plan": work.brief.plan,
            "target_sources_num": str(wanted),
            "current_sources": work.held_lines or "(none yet)",
            "directive": work.request or EMPTY_INPUT,
            "search_results": corpus_search.hits_as_json_lines(hits) or "(no hits)",
        },
        corpus_fields(),
    )
    outside = [source.url for source in draft.sources if source.url not in known_urls]
    if outside:
        msg = f"corpus builder selected invented documents: {outside}"
        raise ValueError(msg)

    if not draft.sources and hits and not held:
        # The model kept nothing although the search answered: the best pages are kept.
        draft.sources = best_pages(hits, wanted)
        logger.warning(
            "corpus builder kept nothing; top search hits kept instead",
            kept=len(draft.sources),
            hits=len(hits),
        )
    draft.sources = with_every_upload(draft.sources, uploaded)
    if not draft.sources and not held:
        msg = (
            "research found no source document to mine: the web search returned "
            f"{len(hits)} usable result(s). Upload documents to the project or set "
            "TAVILY_API_KEY, then run again"
        )
        raise ValueError(msg)

    corpus = write_single_artifact(
        step,
        step.project_id,
        kinds.RESEARCH_CORPUS,
        title=CORPUS_TITLE,
        content={"selection_rationale": draft.selection_rationale},
        summary=corpus_summary(len(held) + len(draft.sources)),
    )
    for source in draft.sources:
        content = source.model_dump(mode="json", exclude={"ref"})
        content["origin"] = origin_of(source.url)
        step.changes.add_item(corpus["artifact_id"], kinds.SOURCE_DOCUMENT, content)
    tell_user(context, step, draft)
    return {
        "research_corpus": corpus,
    }
