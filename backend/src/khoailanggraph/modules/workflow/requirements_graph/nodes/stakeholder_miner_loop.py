"""The stakeholder miner when it works with tools: for each research document that no earlier round
mined, a loop reads the document a page at a time, checks its quotes, writes the observations with
their links to the document, several in one call, and hands in what it found in the document.

An observation is written only when its evidence is in the document word for word; a quote that is
not is refused with the sentence of the document that is most like it, so that the model quotes
again instead of losing the observation."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.content.items import SourceDocumentContent
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import prompt_view
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import held_quote
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    ItemLink,
    MinerSubmission,
    ObservationDraft,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.research.corpus_sources import CORPUS_TITLE
from khoailanggraph.modules.workflow.requirements_graph.research.stakeholder_groups import (
    group_name,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import DraftKind
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopDocument,
    RoleLoop,
    hand_in_with_tools,
)
from khoailanggraph.shared.agents.tools import ToolError, ToolErrorCode
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.texts.plain_text import find_words, nearest_sentence

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.workflow.application.ports import ItemRecord
    from khoailanggraph.modules.workflow.application.run_context import RunContext
    from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
        WorkflowDefinition,
    )
    from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import ItemDraft
    from khoailanggraph.modules.workflow.requirements_graph.step.step_context import StepContext
    from khoailanggraph.modules.workflow.requirements_graph.tools.draft_kinds import LinkReference
    from khoailanggraph.shared.agents.context import SectionText
    from khoailanggraph.shared.kernel.workflow_kinds import LinkType

# The task of the stakeholder miner when it mines one document with its tools.
MINE_WITH_TOOLS_TASK = load_text(GRAPH_PACKAGE, "_mine_with_tools", 1)
# What the model reads when the evidence of an observation is not in its document word for word.
QUOTE_NOT_IN_DOCUMENT = load_text(GRAPH_PACKAGE, "_quote_not_in_document", 1)

# The field of the view of a document that holds its text, which the model reads with its tools.
_TEXT_FIELD = "text"


@dataclass
class Mining:
    """What the mining of the documents of one step works from: the idea of the user, and the
    names of the stakeholder groups found so far, which each document adds to."""

    intent: str
    known_groups: list[str] = field(default_factory=list)


def mine_with_tools(
    context: RunContext,
    step: StepContext,
    definition: WorkflowDefinition,
    mining: Mining,
    documents: Sequence[ItemRecord],
) -> list[tuple[str, str]]:
    """Mine each document with a loop of tool calls, and return what was found in each, under its
    title. The observations are among the changes of the step."""
    readings: list[tuple[str, str]] = []
    for document in documents:
        view = {name: value for name, value in prompt_view(document).items() if name != _TEXT_FIELD}
        sections: dict[str, SectionText] = {
            "output_language": step.run_config.output_language.english_name,
            "intent": mining.intent,
            "known_groups": json.dumps(mining.known_groups, ensure_ascii=False),
            "source": json.dumps(view, ensure_ascii=False),
            "task": MINE_WITH_TOOLS_TASK,
        }
        role_loop = RoleLoop(
            roles.STAKEHOLDER_MINER,
            node_ids.STAKEHOLDER_MINER,
            LoopDocument(kinds.RESEARCH_CORPUS, CORPUS_TITLE),
            observation_drafts(step, document, mining.known_groups),
            MinerSubmission,
            linked_documents=(kinds.RESEARCH_CORPUS,),
        )
        submission = hand_in_with_tools(context, step, definition, role_loop, sections)
        # The report of each document is told once all of them are read; its findings at once.
        step.add_notes(submission.first_notes(context.element(AgentSettings).max_notes_per_answer))
        readings.append((content_of(document, SourceDocumentContent).title, submission.report))
    return readings


def observation_drafts(
    step: StepContext, document: ItemRecord, known_groups: list[str]
) -> tuple[DraftKind, ...]:
    """The kind of item that the miner writes from one document: an observation whose evidence is
    in the document word for word, written as the document writes it, whose group is named as an
    earlier document named it, and which is linked to the document with its evidence as the
    quote."""
    key = str(document["key"])

    def quoted(draft: ItemDraft) -> ItemDraft:
        observation = _observation(draft)
        text = content_of(document, SourceDocumentContent).text
        found = find_words(text, observation.evidence)
        if found is None:
            nearest = nearest_sentence(text, observation.evidence) or "-"
            words = {"key": key, "nearest": nearest}
            raise ToolError(ToolErrorCode.INVALID_ARGUMENT, fill(QUOTE_NOT_IN_DOCUMENT, words))
        named = group_name(observation.stakeholder_name, known_groups)
        return observation.model_copy(update={"evidence": found, "stakeholder_name": named})

    def content(draft: ItemDraft) -> dict[str, object]:
        observation = _observation(draft)
        if observation.stakeholder_name not in known_groups:
            known_groups.append(observation.stakeholder_name)
        return observation.model_dump(mode="json", exclude={"ref", "supersedes"}) | {"source": key}

    def links(draft: ItemDraft) -> list[tuple[LinkType, LinkReference]]:
        quote = held_quote(
            step,
            "target",
            _observation(draft).evidence,
            link_type=kinds.EVIDENCED_BY,
            item_id=document["item_id"],
        )
        return [(kinds.EVIDENCED_BY, ItemLink(item=key, target_quote=quote))]

    return (
        DraftKind(
            kinds.STAKEHOLDER_OBSERVATION,
            ObservationDraft,
            {},
            preparation=quoted,
            item_content=content,
            step_links=links,
        ),
    )


def _observation(draft: ItemDraft) -> ObservationDraft:
    if not isinstance(draft, ObservationDraft):
        msg = f"an observation was drafted as {type(draft).__name__}"
        raise TypeError(msg)
    return draft
