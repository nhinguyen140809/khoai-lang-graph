"""What a step remembers of the earlier steps, and what it leaves for the steps after it.

A recap is built from the saved changes of a step and the directives it took in, never written by
a model, so it is true to the data. A step reads the recaps of the roles that the definition lets
it read, newest first.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ItemAdded,
    ItemChanged,
    ItemDeleted,
    ItemSuperseded,
)
from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import layout_of
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    GRAPH_PACKAGE,
    latest_definition,
)
from khoailanggraph.shared.files.prompt_files import fill, load_text
from khoailanggraph.shared.kernel.directive_source import DirectiveSource
from khoailanggraph.shared.kernel.step_recap import AgentNote, RecapItem, StepReason, StepRecap

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactDirectiveRecord,
        RecapRecord,
        StepRecaps,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId

WHAT_YOU_DID = load_text(GRAPH_PACKAGE, "_what_you_did", 1)
EARLIER_STEPS_IN_SHORT = load_text(GRAPH_PACKAGE, "_earlier_steps_in_short", 1)

_REASONS: Mapping[DirectiveSource, StepReason] = {
    DirectiveSource.MESSAGE: StepReason.MESSAGE,
    DirectiveSource.REVIEW_FEEDBACK: StepReason.REVIEW,
    DirectiveSource.REWORK: StepReason.REWORK,
    DirectiveSource.VALIDATION: StepReason.REWORK,
}


def recaps_for(node: NodeId, run_id: str, recaps: StepRecaps | None) -> list[RecapRecord]:
    """The recaps that a step of `node` reads: of the roles that its role may read in the run,
    then its own in the earlier runs of the project. None for a node without a role."""
    role = latest_definition().graph.nodes()[node].get("agent_role")
    if recaps is None or role is None:
        return []
    roles = latest_definition().roles
    in_run = roles.recap_roles(role)
    if not in_run:
        return []
    earlier = (
        recaps.recaps_of_earlier_runs(run_id, role, roles.memory_of(role).previous_runs)
        if role in in_run
        else []
    )
    return [*earlier, *recaps.recaps_of_run(run_id, in_run)]


def leaves_recap(node: NodeId) -> bool:
    """Whether a step of the node leaves a recap: a node of a role that holds a conversation does
    not, since its turns are remembered by the conversation."""
    role = latest_definition().graph.nodes()[node].get("agent_role")
    return role is None or latest_definition().roles.conversation_of(role) is None


def agent_notes_kept(node: NodeId, notes: Sequence[AgentNote]) -> tuple[AgentNote, ...]:
    """The notes of the agent of a step that its role keeps, by the limits of the definition."""
    role = latest_definition().graph.nodes()[node].get("agent_role")
    if role is None:
        return ()
    return latest_definition().roles.memory_of(role).agent_notes.kept(notes)


def recap_of(
    new: Sequence[ArtifactDirectiveRecord],
    iteration: int,
    changes: ChangeSet,
    agent_notes: Sequence[AgentNote] = (),
) -> StepRecap:
    """What a step did: why it ran, the directives it took in, the items it wrote, each by its
    key and its title, and the notes its agent left for the later steps."""
    reason = next((_REASONS[record["source"]] for record in new), StepReason.START)
    summary = changes.summary()
    titles = _titles(changes)

    def items(keys: Sequence[str]) -> tuple[RecapItem, ...]:
        return tuple(RecapItem(key, titles.get(key, key)) for key in keys)

    return StepRecap(
        reason=reason,
        iteration=iteration,
        directive_ids=tuple(record["id"] for record in new),
        created=items(summary.added),
        changed=items(summary.changed),
        superseded=items(summary.superseded),
        deleted=items(summary.deleted),
        links_added=summary.links_added,
        agent_notes=tuple(agent_notes),
    )


def _titles(changes: ChangeSet) -> dict[str, str]:
    """The title of each item that the changes write, by its key."""
    written: list[ItemEntry] = []
    for change in changes.changes:
        if isinstance(change, ItemAdded | ItemDeleted):
            written.append(change.item)
        elif isinstance(change, ItemChanged | ItemSuperseded):
            written.append(changes.entries.item(change.item_id))
    return {entry.key: _title(entry) for entry in written}


def _title(entry: ItemEntry) -> str:
    title_field = layout_of(entry.kind).title_field
    value = None if title_field is None else entry.content.get(title_field)
    return value if isinstance(value, str) and value.strip() else entry.key


def what_you_did(
    recaps: Sequence[RecapRecord], instructions: Mapping[str, str], summary: str = ""
) -> str:
    """The part of the brief that tells the earlier steps, newest first, then the `summary` of
    the steps before them; empty without any. `instructions` holds the instruction of each
    directive that the step may read, by id."""
    shown = [record for record in recaps if not record["recap"].is_empty]
    if not shown and not summary:
        return ""
    lines = [recap_line(record, instructions) for record in reversed(shown)]
    told = fill(WHAT_YOU_DID, {"steps": "\n".join(lines)})
    if not summary:
        return told
    return f"{told}\n\n{fill(EARLIER_STEPS_IN_SHORT, {'summary': summary})}"


def recap_line(record: RecapRecord, instructions: Mapping[str, str]) -> str:
    """One earlier step as the brief tells it: one JSON object."""
    return json.dumps(_line(record, instructions), ensure_ascii=False)


def _line(record: RecapRecord, instructions: Mapping[str, str]) -> dict[str, object]:
    recap = record["recap"]
    line: dict[str, object] = {
        "run": "this" if record["in_this_run"] else "earlier",
        "step": record["sequence"],
        "role": record["agent_role"],
        "reason": recap.reason,
        "round": recap.iteration,
    }
    took_in = [instructions[key] for key in recap.directive_ids if key in instructions]
    fields = {
        "took_in": took_in,
        "created": [_named(item) for item in recap.created],
        "changed": [_named(item) for item in recap.changed],
        "superseded": [_named(item) for item in recap.superseded],
        "deleted": [_named(item) for item in recap.deleted],
    }
    line.update({name: value for name, value in fields.items() if value})
    if recap.links_added:
        line["links_added"] = recap.links_added
    if recap.agent_notes:
        line["notes"] = [f"{note.kind}: {note.text}" for note in recap.agent_notes]
    return line


def _named(item: RecapItem) -> str:
    """An item as the lines of an index name it: its title, then its key."""
    return item.key if item.title == item.key else f"{item.title} ({item.key})"
