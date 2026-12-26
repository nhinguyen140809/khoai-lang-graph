"""The stakeholder miner: pulls the observations of each stakeholder group, with verbatim evidence,
out of the source documents."""

import json
from collections.abc import Sequence

import structlog

from khoailanggraph.modules.artifacts.domain.content.items import (
    SourceDocumentContent,
    StakeholderObservationContent,
)
from khoailanggraph.modules.workflow.application.ports import ItemRecord
from khoailanggraph.modules.workflow.application.run_context import RunContext
from khoailanggraph.modules.workflow.requirements_engineering import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_engineering import (
    kinds,
    node_ids,
)
from khoailanggraph.modules.workflow.requirements_engineering.agent_settings import AgentSettings
from khoailanggraph.modules.workflow.requirements_engineering.entry_content import content_of
from khoailanggraph.modules.workflow.requirements_engineering.live_items import (
    live_items,
    of_kind,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.links import (
    add_link,
    held_quote,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.model_calls import (
    invoke,
)
from khoailanggraph.modules.workflow.requirements_engineering.nodes.planner import (
    stop_prior_failure,
)
from khoailanggraph.modules.workflow.requirements_engineering.outputs import (
    MinerOutput,
)
from khoailanggraph.modules.workflow.requirements_engineering.refs import item_ref
from khoailanggraph.modules.workflow.requirements_engineering.state import (
    ItemRef,
    REState,
    REStateUpdate,
)
from khoailanggraph.modules.workflow.requirements_engineering.step import (
    StepContext,
    safe_node,
)
from khoailanggraph.modules.workflow.requirements_engineering.views import (
    prompt_view,
)
from khoailanggraph.shared.agents.closed_fields import SCHEMA_SAYS_ALL
from khoailanggraph.shared.text import collapse_whitespace, find_words

logger = structlog.get_logger(__name__)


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


def _reading_report(readings: Sequence[tuple[str, str]]) -> str:
    """One message for the whole mining step: what was found in each document, under its title.

    A single document gives one line; several give one bullet each, so the user can tell which
    document each finding is about."""
    lines = [
        f"**{title.replace('*', '').strip() or 'Document'}**: {report.strip()}"
        for title, report in readings
    ]
    return lines[0] if len(lines) == 1 else "\n".join(f"- {line}" for line in lines)


def group_name(name: str, known: list[str]) -> str:
    """The name of a stakeholder group as the earlier documents wrote it: a name that differs
    from a known one only in case or spacing is that one; any other, with its spacing tidied."""

    def plain(text: str) -> str:
        return " ".join(text.casefold().split())

    return next(
        (existing for existing in known if plain(existing) == plain(name)),
        " ".join(name.split()),
    )


def _mined_before(read_before: Sequence[ItemRecord]) -> tuple[set[str], list[str]]:
    """The documents that earlier rounds mined, and the stakeholder groups that their
    observations name, each once."""
    observed = [content_of(entry, StakeholderObservationContent) for entry in read_before]
    return (
        {observation.source for observation in observed},
        list(dict.fromkeys(observation.stakeholder_name for observation in observed)),
    )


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
    run_config = step.run_config
    entries = step.entries
    corpus = state.get("research_corpus")
    if corpus is None:
        msg = "no research corpus to mine; run the corpus builder first"
        raise ValueError(msg)
    items = live_items(entries, entries.read_artifact(step.project_id, kinds.RESEARCH_CORPUS))
    read_before = of_kind(items, kinds.STAKEHOLDER_OBSERVATION)
    mined_sources, known_groups = _mined_before(read_before)
    source_records = [
        record
        for record in of_kind(items, kinds.SOURCE_DOCUMENT)
        if record["key"] not in mined_sources
    ]

    observations = [item_ref(entry) for entry in read_before]
    readings: list[tuple[str, str]] = []
    for record in source_records:
        source = content_of(record, SourceDocumentContent)
        draft: MinerOutput = invoke(
            roles.STAKEHOLDER_MINER,
            context,
            MinerOutput,
            {
                "output_language": run_config.output_language.english_name,
                "intent": state["initial_intent"],
                "known_groups": json.dumps(known_groups, ensure_ascii=False),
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
            mined.stakeholder_name = group_name(str(mined.stakeholder_name), known_groups)
            if mined.stakeholder_name not in known_groups:
                known_groups.append(mined.stakeholder_name)
            item = step.changes.add_item(
                corpus["artifact_id"],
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
    if not observations:
        _salvage_observations(step, corpus["artifact_id"], source_records, observations)

    if readings:
        step.add_report(_reading_report(readings))
    return {}
