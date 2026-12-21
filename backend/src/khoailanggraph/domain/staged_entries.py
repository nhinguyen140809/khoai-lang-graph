"""The entries of a project as they are after changes that are not saved yet."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.domain.entries import ArtifactEntry, ArtifactKind, ItemEntry, LinkEntry

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.domain.entries import EntryLookup, LinkType

ELICITATION_PLAN = ArtifactKind("elicitation_plan")
# The fields of the plan whose values other entries take, by the reference their schemas use.
PLAN_REFERENCES = {
    "elicitation_plan.topics": "topics",
    "elicitation_plan.stakeholder_types": "stakeholder_types",
}


class StagedEntryLookup:  # noqa: PLR0904 - the interface, and a way to keep each entry
    """Reads an entry as the changes left it, or as it was saved when nothing changed it."""

    def __init__(self, saved: EntryLookup) -> None:
        self._saved = saved
        # The new and the changed entries, in the order they were first put.
        self._artifacts: dict[str, ArtifactEntry] = {}
        self._items: dict[str, ItemEntry] = {}
        self._links: list[LinkEntry] = []

    def clear(self) -> None:
        """Forget the new and the changed entries."""
        self._artifacts.clear()
        self._items.clear()
        self._links.clear()

    # - artifacts -
    def put_artifact(self, artifact: ArtifactEntry) -> ArtifactEntry:
        """Keep a new or a changed artifact."""
        self._artifacts[artifact.id] = artifact
        return artifact

    def artifact(self, artifact_id: str) -> ArtifactEntry:
        """An artifact by its id; `KeyError` when there is none."""
        found = self._artifacts.get(artifact_id) or self._saved.artifact(artifact_id)
        if found is None:
            msg = f"no artifact {artifact_id}"
            raise KeyError(msg)
        return found

    def newest_artifact(
        self, project_id: str, kind: ArtifactKind, subject_id: str | None = None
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

    def plan_values(self, project_id: str) -> dict[str, list[str]]:
        """The values that the elicitation plan offers to other entries, by reference."""
        plan = self.newest_artifact(project_id, ELICITATION_PLAN)
        offered: dict[str, list[str]] = {}
        for reference, name in PLAN_REFERENCES.items():
            values = None if plan is None else plan.content.get(name)
            offered[reference] = (
                [str(value) for value in values] if isinstance(values, list) else []
            )
        return offered

    # - items -
    def put_item(self, item: ItemEntry) -> ItemEntry:
        """Keep a new or a changed item."""
        self._items[item.id] = item
        return item

    def item(self, item_id: str) -> ItemEntry:
        """An item by its id; `KeyError` when there is none."""
        found = self.find_item(item_id)
        if found is None:
            msg = f"no item {item_id}"
            raise KeyError(msg)
        return found

    def find_item(self, item_id: str) -> ItemEntry | None:
        """An item by its id, or None when it does not exist or was deleted."""
        return self._items.get(item_id) or self._saved.item(item_id)

    def items_of(self, artifact_id: str) -> list[ItemEntry]:
        """The items of an artifact, the new ones last."""
        saved = self._saved.items_of(artifact_id)
        return [self._items.get(item.id, item) for item in saved] + self._new_items(
            artifact_id, saved
        )

    def item_count(self, artifact_id: str) -> int:
        """How many items the artifact ever had, the deleted ones included."""
        new = self._new_items(artifact_id, self._saved.items_of(artifact_id))
        return self._saved.item_count(artifact_id) + len(new)

    def _new_items(self, artifact_id: str, saved: Sequence[ItemEntry]) -> list[ItemEntry]:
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

    def links_from(self, item_id: str) -> list[LinkEntry]:
        """The links whose source is the item."""
        new = [link for link in self._links if link.source_id == item_id]
        return self._not_replaced(self._saved.links_from(item_id)) + new

    def links_of_type(self, project_id: str, link_type: LinkType) -> list[LinkEntry]:
        """All links of a type in a project."""
        new = [link for link in self._links if link.link_type == link_type]
        return self._not_replaced(self._saved.links_of_type(project_id, link_type)) + new

    def _not_replaced(self, links: Sequence[LinkEntry]) -> list[LinkEntry]:
        return [link for link in links if not any(new.replaces(link) for new in self._links)]


__all__ = ["StagedEntryLookup"]
