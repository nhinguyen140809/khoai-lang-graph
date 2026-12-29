"""What the reads of the assistant looked at while one message was answered."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts import ArtifactEntry, ItemEntry
    from khoailanggraph.modules.assistant.application.answers import ToolCall
    from khoailanggraph.modules.workflow import ArtifactRef, ItemRef


@dataclass
class ReadLog:
    """The documents and items the tools looked at while one message was answered.

    They become the references of the answer, so that what it was read from shows under it, the way
    the messages of an agent name what they were written from. Each is kept once, in the order it
    was first read, up to `max_references` of each.
    """

    max_references: int
    artifacts: dict[str, ArtifactRef] = field(default_factory=dict)
    items: dict[str, ItemRef] = field(default_factory=dict)
    # Each read that was made, in order: the notes of the step that made them.
    calls: list[ToolCall] = field(default_factory=list)
    # What the tool that ran last read, when it read one record: its title, for the note of it.
    subject: str | None = None

    def note_artifact(self, artifact: ArtifactEntry) -> None:
        """Keep a document that a tool read, once, as a reference of the answer."""
        if len(self.artifacts) < self.max_references:
            self.artifacts.setdefault(
                str(artifact.id),
                {
                    "artifact_id": str(artifact.id),
                    "kind": artifact.kind,
                    "title": artifact.title,
                    "version": artifact.version,
                },
            )

    def note_item(self, item: ItemEntry) -> None:
        """Keep an item that a tool read, once, as a reference of the answer."""
        if len(self.items) < self.max_references:
            self.items.setdefault(
                str(item.id),
                {
                    "item_id": str(item.id),
                    "kind": item.kind,
                    "key": item.key,
                    "version": item.version,
                },
            )
