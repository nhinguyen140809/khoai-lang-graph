"""The items that a node may link to, the quotes that hold a link, and the links and summaries that
a node writes."""

from collections.abc import Sequence
from typing import Literal, NotRequired, TypedDict, Unpack

import structlog

from khoailanggraph.modules.artifacts.domain.errors import IntegrityError
from khoailanggraph.modules.artifacts.domain.rules import link_rules
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    LinkRef,
    MessageLink,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator
from khoailanggraph.modules.workflow.requirements_graph.step.state import (
    ItemRef,
)
from khoailanggraph.modules.workflow.requirements_graph.step.step_context import (
    ReadingStep,
    StepContext,
)
from khoailanggraph.shared.agents.middleware.narration import LoopNote, LoopNoteKind
from khoailanggraph.shared.kernel.workflow_kinds import LinkType

logger = structlog.get_logger(__name__)


Known = dict[str, ItemRef]
# The end of a link that a quote is copied from: its source item or its target item.
type QuoteSide = Literal["source", "target"]


def known_of(step: ReadingStep) -> Known:
    """Every persona and interview message by key, for link resolution."""
    known: Known = {}
    for persona in orchestrator.personas_of(step.entries, step.project_id):
        known[persona["key"]] = {
            "item_id": persona["item_id"],
            "kind": persona["kind"],
            "key": persona["key"],
            "version": persona["version"],
        }
        record = step.entries.read_artifact(
            step.project_id, kinds.INTERVIEW_TRANSCRIPT, subject_id=persona["item_id"]
        )
        if record is None:
            continue
        for message in step.entries.read_items(record["artifact_id"]):
            known[message["key"]] = {
                "item_id": message["item_id"],
                "kind": message["kind"],
                "key": message["key"],
                "version": message["version"],
            }
    return known


def key_of(reference: LinkRef | MessageLink) -> str:
    """The key (or ref) an agent named in a link, whether it gave a key or an object."""
    if isinstance(reference, str):
        return reference
    return reference.message if isinstance(reference, MessageLink) else reference.item


def kind_of(known: Known, reference: LinkRef | MessageLink) -> str | None:
    """The kind of the item that a link names, or None for a key that the step does not know."""
    item = known.get(key_of(reference))
    return None if item is None else item["kind"]


def quotes_of(reference: LinkRef | MessageLink) -> tuple[str | None, str | None]:
    """The words a link is about, on the source and on the target; none for a bare key."""
    if isinstance(reference, str):
        return None, None
    if isinstance(reference, MessageLink):
        return None, reference.target_quote
    return reference.source_quote, reference.target_quote


def _report_dropped(step: StepContext, text: str, **fields: object) -> None:
    """Tell the run log, and the user, that part of an agent's output was not kept.

    A link or a quote that does not hold is dropped instead of failing the step: the rest of the
    output is still good, and the reader sees what was left out instead of a run that stopped."""
    logger.warning("agent output dropped", note=text, **fields)
    step.add_notes([LoopNote(LoopNoteKind.FINDING, text).as_json()])


def held_quote(
    step: StepContext,
    side: QuoteSide,
    quote: str | None,
    *,
    link_type: LinkType,
    item_id: str,
) -> str | None:
    """The quote when the quote rules accept it; None, reported, when they do not.

    A quote must be copied word for word from a text field of the item it quotes. One that does not
    hold says less than it appears to, so it is not kept. The link itself is kept: it is the trace,
    and the quote only narrows it.
    """
    if quote is None:
        return None
    item = step.entries.read_item(item_id)
    violations = link_rules.check_quote(
        side,
        quote,
        link_type=link_type,
        link_type_rules=latest_definition().documents.link_types()[link_type],
        kind=item["kind"],
        content=item["content"],
    )
    if not violations:
        return quote
    _report_dropped(
        step,
        f"A {link_type} link of {item['key']} is kept without its {side} quote "
        f'({violations[0].message}): "{quote[:80]}".',
        link_type=link_type,
        side=side,
        item=str(item["key"]),
        violation=violations[0].message,
    )
    return None


class NewTraceLink(TypedDict):
    """The fields of a trace link that an agent asked for."""

    source_id: str
    target_id: str
    link_type: LinkType
    source_quote: NotRequired[str | None]
    target_quote: NotRequired[str | None]
    note: NotRequired[str | None]


def add_link(step: StepContext, **link: Unpack[NewTraceLink]) -> None:
    """Write a link an agent asked for, or leave it out and say so when it breaks a rule of the
    definition, such as a link of an item to itself: one link is not worth the work of the step."""
    try:
        step.changes.add_link(**link)
    except IntegrityError as exc:
        source, target = (
            step.entries.read_item(item_id)["key"]
            for item_id in (link["source_id"], link["target_id"])
        )
        rules = ", ".join(sorted({violation.rule for violation in exc.violations}))
        _report_dropped(
            step,
            f"The {link['link_type']} link from {source} to {target} was left out ({rules}).",
            link_type=link["link_type"],
        )


def link_each(
    step: StepContext,
    source_id: str,
    link_type: LinkType,
    known: Known,
    references: Sequence[LinkRef | MessageLink],
) -> None:
    """One link of `link_type` per referenced key, with the words it quotes. A key that the step
    does not know is dropped and reported, and so is a quote that does not hold."""
    for reference in references:
        key = key_of(reference)
        target = known.get(key)
        if target is None:
            _report_dropped(
                step,
                f"A {link_type} link to {key} was left out: no item has that key.",
                link_type=link_type,
                key=key,
            )
            continue
        source_quote, target_quote = quotes_of(reference)
        add_link(
            step,
            source_id=source_id,
            target_id=target["item_id"],
            link_type=link_type,
            source_quote=held_quote(
                step, "source", source_quote, link_type=link_type, item_id=source_id
            ),
            target_quote=held_quote(
                step, "target", target_quote, link_type=link_type, item_id=target["item_id"]
            ),
        )


def set_summary(step: StepContext, artifact_id: str, summary: str | None) -> None:
    """The overview of an artifact that a pass updated, when the agent wrote a new one."""
    if summary:
        step.changes.set_artifact_summary(artifact_id, summary)
