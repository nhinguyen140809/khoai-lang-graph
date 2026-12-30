"""The scope that every read tool of a step reads through."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import (
    item_title,
    titles_of_keys,
    transcript_lines,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import kinds
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.elicitation.interviews import (
    participants_of,
)
from khoailanggraph.modules.workflow.requirements_graph.entries.live_items import (
    without_superseded,
)
from khoailanggraph.modules.workflow.requirements_graph.personas import orchestrator

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.modules.workflow.application.ports import (
        ArtifactRef,
        EntryReader,
        ItemRecord,
    )
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


@dataclass(frozen=True)
class ReadScope:
    """What the read tools of one step read: the entries of the step, of one project, of the
    artifact kinds that the role may read."""

    entries: EntryReader
    project_id: str
    readable: Sequence[ArtifactKind]

    def artifacts(self) -> list[tuple[ArtifactRef, list[ItemRecord]]]:
        """Every artifact that the role may read, with all of its items, in the order of the
        kinds."""
        return [
            (ref, self.entries.read_items(ref["artifact_id"]))
            for kind in self.readable
            for ref in self.entries.read_artifact_refs(self.project_id, kind)
        ]

    def interview_lines(
        self, persona: ItemRecord, keeps: Callable[[ItemRecord], bool] = lambda _: True
    ) -> list[str]:
        """The lines of the messages of the interview of a persona that `keeps` keeps, in the order
        of the interview; none before its first question."""
        record = self.entries.read_artifact(
            self.project_id, kinds.INTERVIEW_TRANSCRIPT, subject_id=persona["item_id"]
        )
        if record is None:
            return []
        messages = [item for item in self.entries.read_items(record["artifact_id"]) if keeps(item)]
        return transcript_lines(persona["key"], messages, participants_of(record))

    def readable_item_kinds(self) -> list[ItemKind]:
        """The item kinds that the artifacts the role may read hold, in the order of the kinds."""
        artifact_kinds = latest_definition().documents.artifact_kinds()
        return list(
            dict.fromkeys(
                item_kind
                for kind in self.readable
                for item_kind in artifact_kinds[kind]["item_kinds"]
            )
        )

    def current_items(self) -> list[ItemRecord]:
        """The current items of every artifact that the role may read."""
        return without_superseded([item for _, items in self.artifacts() for item in items])

    def titles_of(self, keys: Sequence[str]) -> list[str]:
        """What the current items of `keys` are called, in the order of the keys; a key that no
        item has is left out."""
        return titles_of_keys(self.current_items(), keys)

    def persona_titles(self, keys: Sequence[str]) -> list[str]:
        """What the personas of `keys` are called; a key that no persona has is left out."""
        personas = self.personas()
        return [item_title(personas[key]) for key in keys if key in personas]

    def personas(self) -> dict[str, ItemRecord]:
        """The personas of the project by key."""
        return {
            persona["key"]: persona
            for persona in orchestrator.personas_of(self.entries, self.project_id)
        }
