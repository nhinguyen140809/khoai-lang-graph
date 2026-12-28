"""The corpus builder when it works with tools: one loop searches, reads what comes back, keeps the
pages in which the people of the study speak, each by the id that the search or the list of
uploads gave it, and hands in why the corpus fits the plan. An upload of the user is kept whether
the loop keeps it or not, since what the user put in the project is read in any case."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import SourceDocumentContent
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import tell_user
from khoailanggraph.modules.workflow.requirements_graph.nodes.source_selection import (
    source_selection_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.closed_fields import (
    corpus_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.corpus_outputs import (
    CorpusSubmission,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import (
    SEARCH_TOOL,
    FoundPages,
    kind_lines,
    search_tool_of,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_sources import (
    CORPUS_TITLE,
    corpus_summary,
    with_every_upload,
)
from khoailanggraph.modules.workflow.requirements_graph.step.single_artifacts import (
    write_single_artifact,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import (
    drafts_with_fields,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopDocument,
    RoleLoop,
    hand_in_with_tools,
    loop_limits,
)
from khoailanggraph.shared.agents.context import EMPTY_INPUT
from khoailanggraph.shared.texts.plain_text import collapse_whitespace

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.workflow.application.ports import ArtifactRef, ItemRecord
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.research.corpus_search import (
        SearchBrief,
        SearchSetup,
    )
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.shared.agents.context import SectionText
    from khoailanggraph.shared.search.contract import SearchHit

# The list of the whole answer of the corpus builder whose closed fields a selection takes.
_SOURCES_LIST = "sources"
# The content of a corpus that the step creates before the loop keeps a page: the rationale of the
# hand-in takes its place.
_EMPTY_CORPUS: Mapping[str, object] = {"selection_rationale": ""}


@dataclass(frozen=True)
class CorpusSearch:
    """What the corpus builder works from in a step: what to search for, the documents that the
    corpus holds, with one line each for the prompt, the uploads that it does not hold yet, and
    what the user asked since the corpus was made."""

    brief: SearchBrief
    held: Sequence[ItemRecord]
    held_lines: str
    uploads: Sequence[SearchHit]
    request: str


def build_corpus_with_tools(
    context: RunContext,
    step: StepContext,
    definition: WorkflowDefinition,
    setup: SearchSetup,
    corpus: CorpusSearch,
) -> ArtifactRef:
    """Run the loop of the corpus builder and write the corpus: the pages that the loop kept, every
    upload that it left out, and why the corpus fits the plan; the reference of the corpus."""
    found = FoundPages()
    for upload in corpus.uploads:
        found.add(upload)
    execution = definition.roles.execution_of(roles.CORPUS_BUILDER)
    max_searches = loop_limits(execution, step.run_config.parameters).max_tool_calls
    held_urls = {content_of(source, SourceDocumentContent).url for source in corpus.held}
    selection = source_selection_kind(found, held_urls)
    role_loop = RoleLoop(
        roles.CORPUS_BUILDER,
        node_ids.CORPUS_BUILDER,
        LoopDocument(kinds.RESEARCH_CORPUS, CORPUS_TITLE, _EMPTY_CORPUS),
        drafts_with_fields({_SOURCES_LIST: selection}, corpus_fields()),
        CorpusSubmission,
        # Without an upload, the corpus holds only what the loop keeps, so it must keep a page.
        required_kinds=() if corpus.uploads else (kinds.SOURCE_DOCUMENT,),
        own_tools={SEARCH_TOOL: search_tool_of(setup, found, max_searches)},
    )
    sections = _sections(corpus, found, context.element(AgentSettings))
    submission = hand_in_with_tools(context, step, definition, role_loop, sections)
    record = step.entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS)
    sources = of_kind(live_items(step.entries, record), kinds.SOURCE_DOCUMENT)
    kept = {content_of(source, SourceDocumentContent).url for source in sources}
    left_out = with_every_upload([], [page for page in corpus.uploads if page["url"] not in kept])
    corpus_ref = write_single_artifact(
        step,
        step.project_id,
        kinds.RESEARCH_CORPUS,
        title=CORPUS_TITLE,
        content={"selection_rationale": submission.selection_rationale},
        summary=corpus_summary(len(sources) + len(left_out)),
    )
    for source in left_out:
        content = source.model_dump(mode="json", exclude={"ref"})
        step.changes.add_item(corpus_ref["artifact_id"], kinds.SOURCE_DOCUMENT, content)
    tell_user(context, step, submission)
    return corpus_ref


def _sections(
    corpus: CorpusSearch, found: FoundPages, limits: AgentSettings
) -> dict[str, SectionText]:
    """What the prompt of the loop reads: the search brief, the documents of the corpus and the
    uploads, each upload under its id with the start of its text."""
    brief = corpus.brief
    uploads = [
        json.dumps(
            {
                "hit_id": page.get("hit_id"),
                "title": page["title"],
                "publisher": page["publisher"],
                "text": collapse_whitespace(page["text"])[: limits.corpus_search_max_snippet_chars],
            },
            ensure_ascii=False,
        )
        for page in found.pages.values()
    ]
    return {
        "output_language": brief.output_language,
        "source_kinds": kind_lines(),
        "intent": brief.intent,
        "plan": brief.plan,
        "target_sources_num": str(brief.target),
        "current_sources": corpus.held_lines or EMPTY_INPUT,
        "uploads": "\n".join(uploads) or EMPTY_INPUT,
        "directive": corpus.request or EMPTY_INPUT,
    }
