"""The changes that one piece of work wants to make to the entries of a project.

The work writes here and not in the store, so nothing of it is seen, and nothing is left behind when
it fails. Every change is checked when it is made, against the saved entries together with the
changes made so far. The changes are saved together, in the order they were made.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.change_sets.change_summary import (
    ChangeSummary,
    summary_of,
)
from khoailanggraph.modules.artifacts.domain.change_sets.changes import (
    ArtifactApproved,
    ArtifactChanged,
    ArtifactCreated,
    ItemAdded,
    ItemChanged,
    ItemDeleted,
    ItemMoved,
    ItemSuperseded,
    LinkAdded,
    Placement,
)
from khoailanggraph.modules.artifacts.domain.change_sets.withdrawal import (
    may_withdraw,
    without_item,
)
from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry, LinkEntry
from khoailanggraph.modules.artifacts.domain.errors import (
    RuleName,
    StaleItemError,
    Violation,
    refuse,
)
from khoailanggraph.modules.artifacts.domain.kinds.keys import ItemPlace
from khoailanggraph.modules.artifacts.domain.kinds.links import SUPERSEDES
from khoailanggraph.modules.artifacts.domain.rules.content_rules import lifecycle_fields
from khoailanggraph.modules.artifacts.domain.rules.entry_rules import EntryRules
from khoailanggraph.modules.artifacts.domain.staged_entries import StagedEntryLookup
from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason, ReviewStatus
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator, Mapping
    from uuid import UUID

    from khoailanggraph.modules.artifacts.domain.change_sets.changes import Change
    from khoailanggraph.modules.artifacts.domain.entries import EntryLookup
    from khoailanggraph.modules.artifacts.domain.kinds.keys import ItemKeys
    from khoailanggraph.modules.artifacts.domain.rules.entry_rules import DefinitionRules
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind


class ChangeSet:  # noqa: PLR0904 - one method for each kind of change
    """Changes that are checked and not saved yet; `entries` reads the project as they leave it.

    A change that breaks a rule raises `IntegrityError` and is left out; the changes before it
    stay. A change that would leave everything as it is, is no change.

    With `expected_version`, an item saved at another version raises `StaleItemError`: somebody
    changed it after it was read. The version is that of the saved item, since the changes made
    here, such as the move of an item into the one that took the place of its parent, are no
    change by somebody else. It is checked again when the change is saved.
    """

    def __init__(
        self,
        saved: EntryLookup,
        definition: DefinitionRules,
        keys: ItemKeys,
        new_id: Callable[[], UUID],
    ) -> None:
        self.entries = StagedEntryLookup(saved)
        self._definition = definition
        self._rules = EntryRules(self.entries, definition)
        self._keys = keys
        self._new_id = new_id
        self._changes: list[Change] = []

    @property
    def changes(self) -> tuple[Change, ...]:
        """The changes, in the order they were made."""
        return tuple(self._changes)

    def clear(self) -> None:
        """Forget all changes: they were saved, or the work failed."""
        self._changes.clear()
        self.entries.clear()

    def discard(self) -> None:
        """Forget all changes for good, and give back the key numbers of their new items."""
        self.clear()
        self._keys.give_back()

    # - artifacts -
    def create_artifact(  # noqa: PLR0913 - the fields of an artifact
        self,
        project_id: ProjectId,
        kind: ArtifactKind,
        *,
        title: str,
        content: Mapping[str, object],
        summary: str | None = None,
        subject_id: ItemId | None = None,
    ) -> ArtifactEntry:
        """Add an artifact, about the item `subject_id` when its kind is about one."""
        if kind not in self._definition.artifact_kinds:
            msg = f"unknown artifact kind {kind}"
            raise ValueError(msg)
        refuse(self._rules.of_new_artifact(project_id, kind, content, subject_id))
        artifact = ArtifactEntry(
            id=ArtifactId(self._new_id()),
            project_id=project_id,
            kind=kind,
            title=title,
            content=dict(content),
            summary=summary,
            subject_id=subject_id,
        )
        self._changes.append(ArtifactCreated(artifact))
        return self.entries.put_artifact(artifact)

    def change_artifact(
        self, artifact_id: ArtifactId, content: Mapping[str, object]
    ) -> ArtifactEntry:
        """Give some content fields of an artifact new values."""
        artifact = self.entries.artifact(artifact_id)
        new_values = _new_values(artifact.content, content)
        if not new_values:
            return artifact
        refuse(self._rules.of_artifact_content(artifact, new_values))
        self._changes.append(ArtifactChanged(artifact_id, content=new_values))
        return self._bump(replace(artifact, content={**artifact.content, **new_values}))

    def summarize_artifact(self, artifact_id: ArtifactId, summary: str) -> ArtifactEntry:
        """Give an artifact a new summary."""
        artifact = self.entries.artifact(artifact_id)
        if artifact.summary == summary:
            return artifact
        self._changes.append(ArtifactChanged(artifact_id, summary=summary))
        return self._bump(replace(artifact, summary=summary))

    def approve_artifact(self, artifact_id: ArtifactId) -> ArtifactEntry:
        """Approve an artifact and its draft items. An artifact that is approved with no draft
        item left stays as it is: it gets no change and no new version."""
        artifact = self.entries.artifact(artifact_id)
        drafts = [
            item
            for item in self.entries.items_of(artifact_id)
            if item.review_status == ReviewStatus.DRAFT
        ]
        if artifact.review_status != ReviewStatus.DRAFT and not drafts:
            return artifact
        for item in drafts:
            self.entries.put_item(
                replace(item, version=item.version + 1, review_status=ReviewStatus.APPROVED)
            )
        self._changes.append(ArtifactApproved(artifact_id))
        if artifact.review_status == ReviewStatus.DRAFT:
            artifact = replace(artifact, review_status=ReviewStatus.APPROVED)
        return self._bump(artifact)

    # - items -
    def add_item(
        self,
        artifact_id: ArtifactId,
        kind: ItemKind,
        content: Mapping[str, object],
        parent_id: ItemId | None = None,
        position: int | None = None,
    ) -> ItemEntry:
        """Add an item with the next key of its kind, last under its parent. With a `position`, it
        shares that place with the item there, which it is about to supersede."""
        artifact = self.entries.artifact(artifact_id)
        refuse(self._rules.of_new_item(artifact, kind, content, parent_id))
        siblings = self.entries.items_under(artifact_id, parent_id)
        subject = None if artifact.subject_id is None else self.entries.item(artifact.subject_id)
        place = ItemPlace(
            project_id=artifact.project_id,
            items_before=self.entries.item_count(artifact_id),
            subject_key=None if subject is None else subject.key,
        )
        item = ItemEntry(
            id=ItemId(self._new_id()),
            project_id=artifact.project_id,
            artifact_id=artifact_id,
            kind=kind,
            key=self._keys.next_key(kind, content, place),
            content=dict(content),
            parent_id=parent_id,
            position=position or max((entry.position for entry in siblings), default=0) + 1,
        )
        self.entries.put_item(item)
        self._changes.append(ItemAdded(item))
        self._bump(artifact)
        return item

    def change_item(
        self,
        item_id: ItemId,
        content: Mapping[str, object],
        *,
        reason: ChangeReason,
        expected_version: int | None = None,
    ) -> ItemEntry:
        """Give some lifecycle fields of an item new values: what happened to it, not its words."""
        item = self._item_at(item_id, expected_version)
        new_values = _new_values(item.content, content)
        if not new_values:
            return item
        refuse(self._rules.of_item_change(item, new_values))
        self._changes.append(ItemChanged(item_id, new_values, reason, expected_version))
        return self._bump_item(replace(item, content={**item.content, **new_values}))

    def rewrite_item(
        self,
        item_id: ItemId,
        content: Mapping[str, object],
        *,
        reason: ChangeReason,
        expected_version: int | None = None,
    ) -> ItemEntry:
        """The item that says `content` in place of an item: the same item when only lifecycle
        fields are new, or else a new item at the same place, which supersedes it.

        The links of the old item stay with its words; the new item starts without any."""
        item = self._item_at(item_id, expected_version)
        new_values = _new_values(item.content, content)
        if new_values.keys() <= lifecycle_fields(item.kind):
            return self.change_item(
                item_id, content, reason=reason, expected_version=expected_version
            )
        refuse(self._rules.of_current(item))
        with self.all_or_nothing():
            rewritten = self.add_item(
                item.artifact_id,
                item.kind,
                {**item.content, **new_values},
                item.parent_id,
                item.position,
            )
            link = LinkEntry(SUPERSEDES, rewritten.id, item_id)
            self._add_link(link, expected_version)
        return rewritten

    def move_item(
        self,
        item_id: ItemId,
        parent_id: ItemId | None,
        position: int | None = None,
        *,
        reason: ChangeReason,
        expected_version: int | None = None,
    ) -> ItemEntry:
        """Move an item, with everything inside it, to a position among the current items under a
        parent of the same artifact: from 1, or last without one. The items around it make room."""
        item = self._item_at(item_id, expected_version)
        refuse(self._rules.of_move(item, parent_id))
        placements = self._placements(item, parent_id, position)
        if not placements:
            return item
        for place in placements:
            entry = self.entries.item(place.item_id)
            self.entries.put_item(
                replace(
                    entry,
                    parent_id=place.parent_id,
                    position=place.position,
                    version=entry.version + 1,
                )
            )
        self._changes.append(ItemMoved(item_id, placements, reason, expected_version))
        self._bump(self.entries.artifact(item.artifact_id))
        return self.entries.item(item_id)

    def delete_item(self, item_id: ItemId, *, expected_version: int | None = None) -> None:
        """Delete an item that nothing takes the place of; its versions stay. It holds no items."""
        item = self._item_at(item_id, expected_version)
        if self._current_children(item):
            refuse([Violation(RuleName.HOLDS_ITEMS, f"{item.key} still holds items")])
        self._changes.append(ItemDeleted(item, expected_version))
        self.entries.delete_item(item_id)
        self._bump(self.entries.artifact(item.artifact_id))

    def withdraw_item(self, item_id: ItemId) -> bool:
        """Take back an item that these changes added, with its changes and the links from it, as
        if it had never been added. False, and nothing changes, when the item was saved before,
        holds items, is the target of a link or took the place of other items."""
        item = self.entries.item(item_id)
        if self._current_children(item) or not may_withdraw(self._changes, item_id):
            return False
        self._changes = without_item(self._changes, item_id)
        self.entries.forget_item(item_id)
        return True

    # - links -
    def add_link(self, link: LinkEntry) -> None:
        """Add a link, in place of the one that it repeats, if any.

        The target of a `supersedes` link becomes superseded, and what it holds goes to the
        source."""
        self._add_link(link)

    # - helpers -
    def _add_link(self, link: LinkEntry, expected_version: int | None = None) -> None:
        refuse(self._rules.of_link(link))
        with self.all_or_nothing():
            self.entries.put_link(link)
            self._changes.append(LinkAdded(link))
            if link.link_type == SUPERSEDES:
                target = self.entries.item(link.target_id)
                for child in self._current_children(target):
                    self.move_item(child.id, link.source_id, reason=ChangeReason.REWORK)
                self._supersede(target, expected_version)

    @contextmanager
    def all_or_nothing(self) -> Iterator[None]:
        """Several changes that make sense only together: when one is refused, or the work that
        makes them fails, none stays."""
        made, entries = list(self._changes), self.entries.snapshot()
        try:
            yield
        except Exception:
            self._changes = made
            self.entries.go_back_to(entries)
            raise

    def summary(self) -> ChangeSummary:
        """The keys of the items that the changes add, change and supersede, and how many links
        they add."""
        return summary_of(self._changes, self.entries)

    def _supersede(self, item: ItemEntry, expected_version: int | None) -> ItemEntry:
        if item.review_status == ReviewStatus.SUPERSEDED:
            return item
        self._changes.append(ItemSuperseded(item.id, expected_version))
        return self._bump_item(replace(item, review_status=ReviewStatus.SUPERSEDED))

    def _item_at(self, item_id: ItemId, expected_version: int | None) -> ItemEntry:
        """An item, which must have been saved at the expected version if there is one."""
        item = self.entries.item(item_id)
        read = self.entries.saved_item(item_id) or item
        if expected_version is not None and read.version != expected_version:
            raise StaleItemError(read.key, read.version, expected_version)
        return item

    def _current_children(self, item: ItemEntry) -> list[ItemEntry]:
        return self._current_under(item.artifact_id, item.id)

    def _current_under(self, artifact_id: ArtifactId, parent_id: ItemId | None) -> list[ItemEntry]:
        return [
            item
            for item in self.entries.items_under(artifact_id, parent_id)
            if item.review_status != ReviewStatus.SUPERSEDED
        ]

    def _placements(
        self, item: ItemEntry, parent_id: ItemId | None, position: int | None
    ) -> tuple[Placement, ...]:
        """The items that stand somewhere else once the item is at its new place: itself, and the
        ones that come after its old and its new place. Only the current items count and are
        numbered: a superseded item is history and keeps the place it had."""

        def others_under(parent: ItemId | None) -> list[ItemEntry]:
            siblings = self._current_under(item.artifact_id, parent)
            return [entry for entry in siblings if entry.id != item.id]

        target = others_under(parent_id)
        index = len(target) if position is None else max(0, min(position - 1, len(target)))
        target.insert(index, item)
        left = [] if item.parent_id == parent_id else others_under(item.parent_id)
        return tuple(
            Placement(entry.id, parent, place)
            for parent, siblings in ((parent_id, target), (item.parent_id, left))
            for place, entry in enumerate(siblings, start=1)
            if (entry.parent_id, entry.position) != (parent, place)
        )

    def _bump(self, artifact: ArtifactEntry) -> ArtifactEntry:
        """The next version of an artifact."""
        return self.entries.put_artifact(replace(artifact, version=artifact.version + 1))

    def _bump_item(self, item: ItemEntry) -> ItemEntry:
        """The next version of an item, which is a next version of its artifact as well."""
        self._bump(self.entries.artifact(item.artifact_id))
        return self.entries.put_item(replace(item, version=item.version + 1))


def _new_values(old: Mapping[str, object], new: Mapping[str, object]) -> dict[str, object]:
    """The fields that `new` says something else for than `old`."""
    return {name: value for name, value in new.items() if name not in old or old[name] != value}


__all__ = ["ChangeSet"]
