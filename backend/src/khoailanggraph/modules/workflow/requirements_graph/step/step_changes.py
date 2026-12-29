"""What a node writes in its step: changes of the change set of the step, which are saved only when
the step succeeded."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain.entries import LinkEntry
from khoailanggraph.modules.workflow.application.ports import ArtifactRef
from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import ANY_KIND
from khoailanggraph.modules.workflow.requirements_graph.step.state import ItemRef
from khoailanggraph.shared.kernel.aggregate_ids import (
    parse_artifact_id,
    parse_item_id,
    parse_project_id,
)

if TYPE_CHECKING:
    from contextlib import AbstractContextManager

    from khoailanggraph.modules.artifacts.domain.change_sets.change_set import ChangeSet
    from khoailanggraph.modules.artifacts.domain.change_sets.change_summary import ChangeSummary
    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, ItemEntry
    from khoailanggraph.modules.artifacts.domain.statuses import ChangeReason
    from khoailanggraph.modules.workflow.requirements_graph.entries.entry_access import (
        EntryAccess,
    )
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType


class StepChanges:
    """The changes of one step, in the words of the nodes.

    Each method makes one change of the change set, which checks it at once, and gives back the
    reference that the state keeps of what it wrote. A change of an artifact of a kind that the
    step may not write raises `KindNotDeclaredError` and is not made.
    """

    def __init__(self, changes: ChangeSet, access: EntryAccess = ANY_KIND) -> None:
        self._changes = changes
        self._access = access

    def all_or_nothing(self) -> AbstractContextManager[None]:
        """Changes that make sense only together: when one fails, none of them stays."""
        return self._changes.all_or_nothing()

    def summary(self) -> ChangeSummary:
        """What the changes of the step do to the items so far, by key."""
        return self._changes.summary()

    # - artifacts -
    def create_artifact(  # noqa: PLR0913 - the fields of an artifact
        self,
        project_id: str,
        kind: ArtifactKind,
        *,
        title: str,
        content: dict[str, object],
        summary: str | None = None,
        subject_id: str | None = None,
    ) -> ArtifactRef:
        """A new artifact of `kind`, about the item `subject_id` when its kind is about one."""
        self._access.check_write(kind)
        return _artifact_ref(
            self._changes.create_artifact(
                parse_project_id(project_id),
                kind,
                title=title,
                content=content,
                summary=summary,
                subject_id=None if subject_id is None else parse_item_id(subject_id),
            )
        )

    def update_artifact_content(self, artifact_id: str, content: dict[str, object]) -> ArtifactRef:
        """Give some content fields of an artifact new values."""
        self._may_write_artifact(artifact_id)
        return _artifact_ref(self._changes.change_artifact(parse_artifact_id(artifact_id), content))

    def set_artifact_summary(self, artifact_id: str, summary: str) -> ArtifactRef:
        """The short overview shown at the top of an artifact."""
        self._may_write_artifact(artifact_id)
        return _artifact_ref(
            self._changes.summarize_artifact(parse_artifact_id(artifact_id), summary)
        )

    def approve_artifact(self, artifact_id: str) -> ArtifactRef:
        """Approve an artifact and its draft items."""
        self._may_write_artifact(artifact_id)
        return _artifact_ref(self._changes.approve_artifact(parse_artifact_id(artifact_id)))

    # - items -
    def add_item(
        self,
        artifact_id: str,
        kind: ItemKind,
        content: dict[str, object],
        *,
        parent_id: str | None = None,
        in_place_of: str | None = None,
    ) -> ItemRef:
        """A new item inside an artifact: last under its parent, or where the item `in_place_of`
        stands, which it is about to take the place of."""
        self._may_write_artifact(artifact_id)
        parent, position = None if parent_id is None else parse_item_id(parent_id), None
        if in_place_of is not None:
            replaced = self._changes.entries.item(parse_item_id(in_place_of))
            parent, position = replaced.parent_id, replaced.position
        return _item_ref(
            self._changes.add_item(parse_artifact_id(artifact_id), kind, content, parent, position)
        )

    def update_item_content(
        self,
        item_id: str,
        content: dict[str, object],
        *,
        reason: ChangeReason,
        expected_version: int | None = None,
    ) -> ItemRef:
        """Give lifecycle fields of an item new values: what happened to it, not what it says.

        `reason` is the change reason of the new version. `expected_version` is the version the
        caller read: when the item has another one, `StaleItemError` is raised.
        """
        self._may_write_item(item_id)
        return _item_ref(
            self._changes.change_item(
                parse_item_id(item_id), content, reason=reason, expected_version=expected_version
            )
        )

    def rewrite_item(
        self,
        item_id: str,
        content: dict[str, object],
        *,
        reason: ChangeReason,
        expected_version: int | None = None,
    ) -> ItemRef:
        """The item that says `content` in place of an item: the same one when only lifecycle
        fields are new, or else a new item that takes its place and has no links yet."""
        self._may_write_item(item_id)
        return _item_ref(
            self._changes.rewrite_item(
                parse_item_id(item_id), content, reason=reason, expected_version=expected_version
            )
        )

    def drop_item(self, item_id: str) -> None:
        """Drop an item that nothing takes the place of. An item that this step added is taken
        back, as if it had never been written, so that the history does not keep a mistake of
        the step; it is deleted instead when something else of the step rests on it, as any item
        of an earlier step is, and its versions stay. A `supersedes` link drops its target by
        itself."""
        self._may_write_item(item_id)
        parsed = parse_item_id(item_id)
        if not self._changes.withdraw_item(parsed):
            self._changes.delete_item(parsed)

    def add_link(  # noqa: PLR0913 - the fields of a link
        self,
        *,
        source_id: str,
        target_id: str,
        link_type: LinkType,
        source_quote: str | None = None,
        target_quote: str | None = None,
        note: str | None = None,
    ) -> None:
        """One trace link from an item of the step, in place of the one that it repeats, if any."""
        self._may_write_item(source_id)
        self._changes.add_link(
            LinkEntry(
                link_type,
                parse_item_id(source_id),
                parse_item_id(target_id),
                source_quote,
                target_quote,
                note,
            )
        )

    def _may_write_artifact(self, artifact_id: str) -> None:
        self._access.check_write(
            self._changes.entries.artifact(parse_artifact_id(artifact_id)).kind
        )

    def _may_write_item(self, item_id: str) -> None:
        item = self._changes.entries.item(parse_item_id(item_id))
        self._access.check_write(self._changes.entries.artifact(item.artifact_id).kind)


def _artifact_ref(artifact: ArtifactEntry) -> ArtifactRef:
    return ArtifactRef(
        artifact_id=str(artifact.id),
        kind=artifact.kind,
        title=artifact.title,
        version=artifact.version,
    )


def _item_ref(item: ItemEntry) -> ItemRef:
    return ItemRef(item_id=str(item.id), kind=item.kind, key=item.key, version=item.version)


__all__ = ["StepChanges"]
