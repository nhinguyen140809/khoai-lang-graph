"""The entries of a project as they are after changes that are not saved yet."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.entries import (
    ArtifactEntry,
    EntryLookup,
    ItemEntry,
    LinkEntry,
)
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind
from khoailanggraph.shared.narrowing import texts_in

if TYPE_CHECKING:
    from collections.abc import Iterable, Sequence

    from khoailanggraph.shared.kernel.workflow_kinds import LinkType


type Snapshot = tuple[
    dict[ArtifactId, ArtifactEntry], dict[ItemId, ItemEntry], set[ItemId], list[LinkEntry]
]


class StagedEntryLookup(EntryLookup):  # noqa: PLR0904 - the interface, and a way to keep each entry
    """Reads an entry as the changes left it, or as it was saved when nothing changed it."""

    def __init__(self, saved: EntryLookup) -> None:
        self._saved = saved
        # The new and the changed entries, in the order they were first put.
        self._artifacts: dict[ArtifactId, ArtifactEntry] = {}
        self._items: dict[ItemId, ItemEntry] = {}
        # The saved items that the changes delete.
        self._deleted: set[ItemId] = set()
        self._links: list[LinkEntry] = []

    def clear(self) -> None:
        """Forget the new and the changed entries."""
        self._artifacts.clear()
        self._items.clear()
        self._deleted.clear()
        self._links.clear()

    def snapshot(self) -> Snapshot:
        """The new and the changed entries as they are now."""
        return dict(self._artifacts), dict(self._items), set(self._deleted), list(self._links)

    def go_back_to(self, snapshot: Snapshot) -> None:
        """Forget what was put since the snapshot."""
        self._artifacts, self._items, self._deleted, self._links = snapshot

    # - artifacts -
    def put_artifact(self, artifact: ArtifactEntry) -> ArtifactEntry:
        """Keep a new or a changed artifact."""
        self._artifacts[artifact.id] = artifact
        return artifact

    def artifact(self, artifact_id: ArtifactId) -> ArtifactEntry:
        """An artifact by its id; `KeyError` when there is none."""
        found = self._artifacts.get(artifact_id) or self._saved.artifact(artifact_id)
        if found is None:
            msg = f"no artifact {artifact_id}"
            raise KeyError(msg)
        return found

    def newest_artifact(
        self, project_id: ProjectId, kind: ArtifactKind, subject_id: ItemId | None = None
    ) -> ArtifactEntry | None:
        """The artifact of a kind that was created last, about `subject_id` when it is given."""
        saved = self._saved.newest_artifact(project_id, kind, subject_id)
        for staged in reversed(self._artifacts.values()):
            if (
                (staged.project_id, staged.kind) == (project_id, kind)
                and subject_id in {None, staged.subject_id}
                and self._saved.artifact(staged.id) is None
            ):
                return staged
        return None if saved is None else self._artifacts.get(saved.id, saved)

    def artifacts_of_kind(self, project_id: ProjectId, kind: ArtifactKind) -> list[ArtifactEntry]:
        """The artifacts of a kind in a project, the oldest first, as the changes left them; a new
        one comes after the saved ones."""
        saved = self._saved.artifacts_of_kind(project_id, kind)
        known = {artifact.id for artifact in saved}
        added = [
            staged
            for staged in self._artifacts.values()
            if (staged.project_id, staged.kind) == (project_id, kind)
            and staged.id not in known
            and self._saved.artifact(staged.id) is None
        ]
        return [self._artifacts.get(artifact.id, artifact) for artifact in saved] + added

    def offered_values(
        self, project_id: ProjectId, references: Iterable[str]
    ) -> dict[str, list[str]]:
        """The values that artifacts offer to other entries, by reference. A reference is the kind
        of the artifact and the name of the field that lists them, such as `plan.topics`."""
        offered: dict[str, list[str]] = {}
        for reference in references:
            kind, _, field = reference.partition(".")
            artifact = self.newest_artifact(project_id, ArtifactKind(kind))
            values = None if artifact is None else artifact.content.get(field)
            offered[reference] = texts_in(values)
        return offered

    # - items -
    def put_item(self, item: ItemEntry) -> ItemEntry:
        """Keep a new or a changed item."""
        self._items[item.id] = item
        return item

    def forget_item(self, item_id: ItemId) -> None:
        """Forget a new item and the links from it."""
        del self._items[item_id]
        self._links = [link for link in self._links if link.source_id != item_id]

    def delete_item(self, item_id: ItemId) -> None:
        """Hide an item, which then reads like a missing one."""
        self._items.pop(item_id, None)
        self._deleted.add(item_id)

    def item(self, item_id: ItemId) -> ItemEntry:
        """An item by its id; `KeyError` when there is none."""
        found = self.find_item(item_id)
        if found is None:
            msg = f"no item {item_id}"
            raise KeyError(msg)
        return found

    def saved_item(self, item_id: ItemId) -> ItemEntry | None:
        """An item as it was saved, before the changes; None for a new one."""
        return self._saved.item(item_id)

    def find_item(self, item_id: ItemId) -> ItemEntry | None:
        """An item by its id, or None when it does not exist or was deleted."""
        if item_id in self._deleted:
            return None
        return self._items.get(item_id) or self._saved.item(item_id)

    def items_of(self, artifact_id: ArtifactId) -> list[ItemEntry]:
        """The items of an artifact, in the order of their positions."""
        saved = self._saved.items_of(artifact_id)
        items = [self._items.get(item.id, item) for item in saved if item.id not in self._deleted]
        return sorted(
            items + self._new_items(artifact_id, saved), key=lambda item: (item.position, item.key)
        )

    def items_under(self, artifact_id: ArtifactId, parent_id: ItemId | None) -> list[ItemEntry]:
        """The items of an artifact with the same parent, or without one, in their order."""
        return [item for item in self.items_of(artifact_id) if item.parent_id == parent_id]

    def item_count(self, artifact_id: ArtifactId) -> int:
        """How many items the artifact ever had, the deleted ones included."""
        new = self._new_items(artifact_id, self._saved.items_of(artifact_id))
        return self._saved.item_count(artifact_id) + len(new)

    def _new_items(self, artifact_id: ArtifactId, saved: Sequence[ItemEntry]) -> list[ItemEntry]:
        known = {item.id for item in saved}
        return [
            item
            for item in self._items.values()
            if item.artifact_id == artifact_id and item.id not in known
        ]

    # - links -
    def put_link(self, link: LinkEntry) -> None:
        """Keep a new link, in place of the one that it repeats, if any."""
        self._links = [other for other in self._links if not link.replaces(other)]
        self._links.append(link)

    def links_from(self, item_id: ItemId) -> list[LinkEntry]:
        """The links whose source is the item."""
        new = [link for link in self._links if link.source_id == item_id]
        return self._not_replaced(self._saved.links_from(item_id)) + new

    def links_of_type(self, project_id: ProjectId, link_type: LinkType) -> list[LinkEntry]:
        """All links of a type in a project."""
        new = [link for link in self._links if link.link_type == link_type]
        return self._not_replaced(self._saved.links_of_type(project_id, link_type)) + new

    def _not_replaced(self, links: Sequence[LinkEntry]) -> list[LinkEntry]:
        return [link for link in links if not any(new.replaces(link) for new in self._links)]


__all__ = ["StagedEntryLookup"]
