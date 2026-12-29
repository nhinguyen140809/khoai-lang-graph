"""What a step did, kept so that later steps remember it: the workflow writes it when a step ends,
the runs keep it with the step and show it."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum


class StepReason(StrEnum):
    """Why a step ran."""

    # The first step of its node in the run, or one that nothing sent back.
    START = "start"
    # A review, an analysis or a validation sent the work back.
    REWORK = "rework"
    # A message of the user, which the router sent to the node.
    MESSAGE = "message"
    # What the user wrote at a review.
    REVIEW = "review"


class AgentNoteKind(StrEnum):
    """What a note of an agent to the later steps says."""

    # Why it chose what it chose.
    REASON = "reason"
    # What it left undone, and why.
    LEFT_UNDONE = "left_undone"
    # What the next step should check.
    CHECK_NEXT = "check_next"


@dataclass(frozen=True, slots=True)
class AgentNote:
    """A note that the agent of a step wrote for the steps after it: a note, never a fact."""

    kind: AgentNoteKind
    text: str

    def as_json(self) -> dict[str, str]:
        """The note as a JSON object."""
        return {"kind": self.kind, "text": self.text}


@dataclass(frozen=True, slots=True)
class RecapItem:
    """An item that a step wrote, by its key and what it is called when the step wrote it."""

    key: str
    title: str

    def as_json(self) -> dict[str, str]:
        """The item as a JSON object."""
        return {"key": self.key, "title": self.title}


@dataclass(frozen=True, slots=True, kw_only=True)
class StepRecap:
    """What a step that succeeded did. Every field but `agent_notes` is built from the saved
    changes of the step; `agent_notes` is what its agent wrote for the steps after it."""

    reason: StepReason
    iteration: int
    directive_ids: tuple[str, ...] = ()
    created: tuple[RecapItem, ...] = ()
    # The items whose lifecycle fields the step changed.
    changed: tuple[RecapItem, ...] = ()
    superseded: tuple[RecapItem, ...] = ()
    # The items that the step deleted, which nothing takes the place of.
    deleted: tuple[RecapItem, ...] = ()
    links_added: int = 0
    agent_notes: tuple[AgentNote, ...] = ()

    def as_json(self) -> dict[str, object]:
        """The recap as a JSON object."""
        return {
            "reason": self.reason,
            "iteration": self.iteration,
            "directive_ids": list(self.directive_ids),
            "created": [item.as_json() for item in self.created],
            "changed": [item.as_json() for item in self.changed],
            "superseded": [item.as_json() for item in self.superseded],
            "deleted": [item.as_json() for item in self.deleted],
            "links_added": self.links_added,
            "agent_notes": [note.as_json() for note in self.agent_notes],
        }

    @classmethod
    def of_json(cls, value: Mapping[str, object]) -> StepRecap:
        """The recap that `as_json` wrote."""
        iteration, links = value.get("iteration", 0), value.get("links_added", 0)
        return cls(
            reason=StepReason(str(value["reason"])),
            iteration=iteration if isinstance(iteration, int) else 0,
            directive_ids=_strings(value.get("directive_ids")),
            created=_items(value.get("created")),
            changed=_items(value.get("changed")),
            superseded=_items(value.get("superseded")),
            deleted=_items(value.get("deleted")),
            links_added=links if isinstance(links, int) else 0,
            agent_notes=_agent_notes(value.get("agent_notes")),
        )

    @property
    def is_empty(self) -> bool:
        """Whether the step took in no directive and wrote nothing."""
        written = (
            self.created or self.changed or self.superseded or self.deleted or self.links_added
        )
        return not (self.directive_ids or written)


def _strings(value: object) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, str):
        return ()
    return tuple(str(entry) for entry in value)


def _items(value: object) -> tuple[RecapItem, ...]:
    if not isinstance(value, Sequence) or isinstance(value, str):
        return ()
    items: list[RecapItem] = []
    for entry in value:
        key = entry.get("key") if isinstance(entry, Mapping) else None
        if key is not None:
            items.append(RecapItem(str(key), str(entry.get("title", key))))
    return tuple(items)


def _agent_notes(value: object) -> tuple[AgentNote, ...]:
    if not isinstance(value, Sequence) or isinstance(value, str):
        return ()
    return tuple(
        AgentNote(AgentNoteKind(str(entry.get("kind"))), str(entry.get("text", "")))
        for entry in value
        if isinstance(entry, Mapping) and entry.get("kind") in set(AgentNoteKind)
    )
