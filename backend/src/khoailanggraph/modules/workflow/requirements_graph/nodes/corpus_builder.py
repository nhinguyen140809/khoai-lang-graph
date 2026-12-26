"""The corpus builder: searches the web and the uploads of the project for the documents that the
research reads, and keeps the source documents it chose."""

import json
from collections.abc import Mapping, Sequence

import structlog
from pydantic import BaseModel

from khoailanggraph.modules.workflow.application.ports import (
    Search,
)
from khoailanggraph.modules.workflow.application.run_context import ResearchSources, RunContext
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    summary_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
    tell_user,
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
    best_pages,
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
from khoailanggraph.shared.agents.chat_messages import ChatMessage
from khoailanggraph.shared.agents.loop import Chat
from khoailanggraph.shared.agents.model_client import ReasoningMode
from khoailanggraph.shared.search.contract import SearchHit

logger = structlog.get_logger(__name__)


def _search_for_corpus(
    state: REState,
    context: RunContext,
    step: ReadingStep,
    search: Search,
    brief: list[ChatMessage],
) -> list[SearchHit]:
    """The pages that the corpus builder finds by searching on its own, as the brief says."""
    limits = context.element(AgentSettings)
    idea = str(state["initial_intent"])
    client = context.client_of(roles.CORPUS_BUILDER)

    def chat_with(tool: type[BaseModel], reasoning: ReasoningMode = ReasoningMode.DEFAULT) -> Chat:
        return lambda messages: client.turn(messages, [tool], reasoning)

    grade_with = chat_with(page_grading.PageLabels, ReasoningMode.OFF)

    def grade(query: str, pages: Sequence[Mapping[str, object]]) -> list[page_grading.Voice]:
        return page_grading.voices_of(grade_with, idea, query, pages, limits)

    setup = corpus_search.SearchSetup(
        search,
        limits,
        on_search=lambda note: step.add_notes([note]),
        grade=grade,
    )
    search_with = chat_with(corpus_search.search_tool(limits))
    return corpus_search.run_search_loop(search_with, setup, brief)


@safe_node(node_ids.CORPUS_BUILDER)
def corpus_builder_node(  # noqa: PLR0914 - older than the rule
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    """The corpus step (MAJ-EVAL): search the world, keep what carries voices.

    The agent searches on its own, then one structured call curates the pages it found. A corpus
    that exists only grows: the agent searches for what it lacks, or not at all.
    """
    if stop_prior_failure(state):
        return {}
    run_config = step.run_config
    entries = step.entries
    plan_record, topics, stakeholder_types = plan_terms(step)
    corpus_record = entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS)
    held = of_kind(live_items(entries, corpus_record), kinds.SOURCE_DOCUMENT)
    directive = step.brief.instruction(step.brief.feedback(node_ids.CHECKPOINT_PLAN))
    wanted = int(run_config.parameters.target_sources_num)

    research = context.element(ResearchSources)
    documents_tool = research.uploaded_documents
    uploaded = documents_tool(str(step.project_id)) if documents_tool is not None else []
    uploaded = new_pages(uploaded, held)
    plan_json = (
        json.dumps(plan_record["content"], ensure_ascii=False)
        if plan_record is not None
        else "(no plan; cover the intent's obvious stakeholder types)"
    )
    held_lines = summary_lines(held, ("title", "source_type", "relevance_reason"))
    brief = corpus_search.task_messages(
        str(state["initial_intent"]), plan_json, wanted, held=held_lines, request=directive
    )
    found = _search_for_corpus(state, context, step, research.search, brief)
    if not found and not held:
        # The agent never called the tool: the queries of the plan still find some documents.
        queries = plan_queries.research_queries(topics, stakeholder_types, state["initial_intent"])
        found = list(research.search(queries).hits)
    hits = [*uploaded, *new_pages(found, held)]
    if corpus_record is not None and held and not hits:
        return {"research_corpus": artifact_ref(corpus_record)}
    known_urls = {str(hit.get("url", "")) for hit in hits}

    draft: CorpusBuilderOutput = invoke(
        roles.CORPUS_BUILDER,
        context,
        CorpusBuilderOutput,
        {
            "output_language": run_config.output_language.english_name,
            "intent": state["initial_intent"],
            "plan": plan_json,
            "target_sources_num": str(wanted),
            "current_sources": held_lines or "(none yet)",
            "directive": directive or "(none)",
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
        title="Research corpus",
        content={"selection_rationale": draft.selection_rationale},
        summary=f"{len(held) + len(draft.sources)} documents",
    )
    for source in draft.sources:
        content = source.model_dump(mode="json", exclude={"ref"})
        content["origin"] = origin_of(source.url)
        step.changes.add_item(corpus["artifact_id"], kinds.SOURCE_DOCUMENT, content)
    tell_user(context, step, draft)
    return {
        "research_corpus": corpus,
    }
