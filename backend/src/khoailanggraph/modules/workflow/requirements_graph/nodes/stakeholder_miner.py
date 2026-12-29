"""The stakeholder miner: pulls the observations of each stakeholder group, with verbatim evidence,
out of the source documents."""

import json
from collections.abc import Sequence

import structlog

from khoailanggraph.modules.artifacts.domain.content.items import (
    SourceDocumentContent,
)
from khoailanggraph.modules.workflow.application.ports import ItemRecord
from khoailanggraph.modules.workflow.application.run_context import RunContext, WorkflowVersion
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    prompt_view,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds, node_ids
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    definition_of_run,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    live_items,
    of_kind,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.links import (
    add_link,
    held_quote,
)
from khoailanggraph.modules.workflow.requirements_graph.node_calls.model_calls import (
    invoke,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.planner import (
    stop_prior_failure,
)
from khoailanggraph.modules.workflow.requirements_graph.nodes.stakeholder_miner_loop import (
    Mining,
    mine_with_tools,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    MinerOutput,
)
from khoailanggraph.modules.workflow.requirements_graph.research.agent_settings import (
    AgentSettings,
)
from khoailanggraph.modules.workflow.requirements_graph.research.stakeholder_groups import (
    group_name,
    mined_before,
    reading_report,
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
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.texts.plain_text import collapse_whitespace, find_words

logger = structlog.get_logger(__name__)

# Why the run stops when no document holds the words of a stakeholder: an interviewee built on
# anything else would rest on no evidence.
NO_STAKEHOLDER_STATEMENT = (
    "No research document holds a statement of the people concerned, so no interviewee can be "
    "built on evidence. Add documents in which they speak, such as interviews, surveys or "
    "complaints, and run the research again."
)


class NoStakeholderStatementError(ValueError):
    """The research documents hold no statement of a stakeholder."""


SALVAGE_SENTENCE_MIN = 60

SALVAGE_SENTENCE_MAX = 400


def _salvage_observations(
    step: StepContext,
    artifact_id: str,
    source_records: Sequence[ItemRecord],
    observations: list[ItemRef],
) -> None:
    """Keep one verbatim sentence per document when the model quoted loosely on every source.

    The corpus stays mineable and every quote stays in its source; the warning records that this
    was a salvage path."""
    for record in source_records:
        sentence = next(
            (
                part.strip()
                for part in collapse_whitespace(
                    content_of(record, SourceDocumentContent).text
                ).split(". ")
                if SALVAGE_SENTENCE_MIN <= len(part.strip()) <= SALVAGE_SENTENCE_MAX
            ),
            "",
        )
        if not sentence:
            continue
        item = step.changes.add_item(
            artifact_id,
            kinds.STAKEHOLDER_OBSERVATION,
            {
                "stakeholder_name": "Document",
                "description": "Context stated by the source document.",
                "dimension": "context",
                "evidence": sentence,
                "source": str(record["key"]),
            },
        )
        step.changes.add_link(
            source_id=item["item_id"],
            target_id=record["item_id"],
            link_type=kinds.EVIDENCED_BY,
        )
        observations.append(item)
        logger.warning("miner salvaged a sentence", source=str(record["key"]))


@safe_node(node_ids.STAKEHOLDER_MINER)
def stakeholder_miner_node(
    state: REState,
    context: RunContext,
    step: StepContext,
) -> REStateUpdate:
    """The mining step (MAJ-EVAL): stakeholder tuples with verbatim evidence.

    One structured call per source document; every observation must quote the
    document word for word and name the document's key, or the node fails —
    a fabricated quote never enters the store. Refs are renumbered across the
    whole node response, unique per response as the entries contract demands. A document that was
    read in an earlier round is not read again: its observations are kept.
    """
    if stop_prior_failure(state):
        return {}
    entries = step.entries
    corpus = state.get("research_corpus")
    if corpus is None:
        msg = "no research corpus to mine; run the corpus builder first"
        raise ValueError(msg)
    items = live_items(entries, entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS))
    read_before = of_kind(items, kinds.STAKEHOLDER_OBSERVATION)
    mined_sources, known_groups = mined_before(read_before)
    source_records = [
        record
        for record in of_kind(items, kinds.SOURCE_DOCUMENT)
        if record["key"] not in mined_sources
    ]

    mining = Mining(state["initial_intent"], known_groups)
    run_definition = definition_of_run(context.element(WorkflowVersion).number)
    if works_with_tools(run_definition, roles.STAKEHOLDER_MINER):
        readings = mine_with_tools(context, step, run_definition, mining, source_records)
        corpus_items = live_items(
            entries, entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS)
        )
        if not of_kind(corpus_items, kinds.STAKEHOLDER_OBSERVATION):
            raise NoStakeholderStatementError(NO_STAKEHOLDER_STATEMENT)
    else:
        readings, observations = _mine_in_one_call(
            context, step, corpus["artifact_id"], mining, source_records
        )
        if not read_before and not observations:
            _salvage_observations(step, corpus["artifact_id"], source_records, observations)
    if readings:
        step.add_report(reading_report(readings))
    return {}


def _mine_in_one_call(
    context: RunContext,
    step: StepContext,
    corpus_id: str,
    mining: Mining,
    documents: Sequence[ItemRecord],
) -> tuple[list[tuple[str, str]], list[ItemRef]]:
    """Mine each document with one structured call, and return what was found in each, under its
    title, and the observations written. An observation that names another document, or whose
    evidence is not in the document word for word, is left out."""
    observations: list[ItemRef] = []
    readings: list[tuple[str, str]] = []
    for record in documents:
        source = content_of(record, SourceDocumentContent)
        draft: MinerOutput = invoke(
            roles.STAKEHOLDER_MINER,
            context,
            MinerOutput,
            {
                "output_language": step.run_config.output_language.english_name,
                "intent": mining.intent,
                "known_groups": json.dumps(mining.known_groups, ensure_ascii=False),
                "source": json.dumps(prompt_view(record), ensure_ascii=False),
                "document": source.text,
            },
            SCHEMA_SAYS_ALL,
        )
        for mined in draft.observations:
            if str(mined.source) != str(record["key"]):
                logger.warning(
                    "miner observation skipped: wrong source",
                    dimension=str(mined.dimension),
                    cites=str(mined.source),
                    actual=str(record["key"]),
                )
                continue
            # The model may quote with another case or across a line break: the document says how
            # the words are written.
            quoted = find_words(source.text, str(mined.evidence))
            if quoted is None:
                logger.warning(
                    "miner observation skipped: evidence not verbatim",
                    dimension=str(mined.dimension),
                    evidence=str(mined.evidence)[:100],
                    source=str(record["key"]),
                )
                continue
            mined.evidence = quoted
            mined.stakeholder_name = group_name(str(mined.stakeholder_name), mining.known_groups)
            if mined.stakeholder_name not in mining.known_groups:
                mining.known_groups.append(mined.stakeholder_name)
            item = step.changes.add_item(
                corpus_id,
                kinds.STAKEHOLDER_OBSERVATION,
                mined.model_dump(mode="json", exclude={"ref"}),
            )
            add_link(
                step,
                source_id=item["item_id"],
                target_id=record["item_id"],
                link_type=kinds.EVIDENCED_BY,
                target_quote=held_quote(
                    step,
                    "target",
                    str(mined.evidence),
                    link_type=kinds.EVIDENCED_BY,
                    item_id=record["item_id"],
                ),
            )
            observations.append(item)
        step.add_notes(draft.first_notes(context.element(AgentSettings).max_notes_per_answer))
        readings.append((source.title, draft.report))
    return readings, observations
