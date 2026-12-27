"""The saved entries of a project and its key counters, in memory."""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.entries import EntryLookup
from khoailanggraph.modules.artifacts.domain.kinds.keys import KeyNumbers

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry, LinkEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, LinkType


class InMemoryEntryLookup(EntryLookup):
    """An `EntryLookup` over dicts, which a test fills."""

    def __init__(self) -> None:
        self.artifacts: dict[ArtifactId, ArtifactEntry] = {}
        self.items: dict[ItemId, ItemEntry] = {}
        self.links: list[LinkEntry] = []

    def artifact(self, artifact_id: ArtifactId) -> ArtifactEntry | None:
        return self.artifacts.get(artifact_id)

    def newest_artifact(
        self, project_id: ProjectId, kind: ArtifactKind, subject_id: ItemId | None = None
    ) -> ArtifactEntry | None:
        found = [
            entry
            for entry in self.artifacts.values()
            if (entry.project_id, entry.kind) == (project_id, kind)
            and subject_id in {None, entry.subject_id}
        ]
        return found[-1] if found else None

    def artifacts_of_kind(self, project_id: ProjectId, kind: ArtifactKind) -> list[ArtifactEntry]:
        return [
            entry
            for entry in self.artifacts.values()
            if (entry.project_id, entry.kind) == (project_id, kind)
        ]

    def item(self, item_id: ItemId) -> ItemEntry | None:
        return self.items.get(item_id)

    def items_of(self, artifact_id: ArtifactId) -> list[ItemEntry]:
        items = [item for item in self.items.values() if item.artifact_id == artifact_id]
        return sorted(items, key=lambda item: (item.position, item.key))

    def item_count(self, artifact_id: ArtifactId) -> int:
        return len(self.items_of(artifact_id))

    def links_from(self, item_id: ItemId) -> list[LinkEntry]:
        return [link for link in self.links if link.source_id == item_id]

    def links_of_type(self, project_id: ProjectId, link_type: LinkType) -> list[LinkEntry]:
        return [
            link
            for link in self.links
            if link.link_type == link_type and self.items[link.source_id].project_id == project_id
        ]


class InMemoryKeyNumbers(KeyNumbers):
    """The counters of the item keys, by project and counter, from the last numbers given."""

    def __init__(self, last: Mapping[tuple[ProjectId, str], int] | None = None) -> None:
        self._last = Counter(last or {})
        self._given: dict[tuple[ProjectId, str], tuple[int, int]] = {}

    def next_number(self, project_id: ProjectId, counter: str) -> int:
        key = (project_id, counter)
        first_before = self._given.get(key, (self._last[key], 0))[0]
        self._last[key] += 1
        self._given[key] = (first_before, self._last[key])
        return self._last[key]

    def give_back(self) -> None:
        for key, (first_before, last) in self._given.items():
            if self._last[key] == last:
                self._last[key] = first_before
        self._given.clear()
