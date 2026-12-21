"""The changes that one piece of work wants to make to the entries of a project.

The work writes here and not in the store, so nothing of it is seen, and nothing is left behind when
it fails. Every change is checked when it is made, against the saved entries together with the
changes made so far. The changes are saved together, in the order they were made.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from khoailanggraph.domain import rules
from khoailanggraph.domain.entries import ArtifactEntry, ItemEntry
from khoailanggraph.domain.errors import IntegrityError, RuleName, StaleItemError, Violation
from khoailanggraph.domain.keys import (
    BACKLOG_COUNTER,
    KEY_PREFIXES,
    backlog_key,
    interview_message_key,
    key,
)
from khoailanggraph.domain.links import ACYCLIC_LINK_TYPES, has_cycle
from khoailanggraph.domain.staged_entries import StagedEntryLookup
from khoailanggraph.domain.statuses import ReviewStatus

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping, Sequence

    from khoailanggraph.domain.entries import (
        ArtifactKind,
        EntryLookup,
        ItemKind,
        KeyNumbers,
        LinkEntry,
    )


# What the definition says of a kind that a project has only one artifact of.
ONE_PER_PROJECT = "one"


@dataclass(frozen=True, slots=True)
class ArtifactCreated:
    """A new artifact."""

    artifact: ArtifactEntry


@dataclass(frozen=True, slots=True)
class ArtifactChanged:
    """New values for some content fields, or a new summary, of an artifact."""

    artifact_id: str
    content: Mapping[str, object] | None = None
    summary: str | None = None


@dataclass(frozen=True, slots=True)
class ArtifactApproved:
    """An artifact and its draft items are approved."""

    artifact_id: str


@dataclass(frozen=True, slots=True)
class ItemAdded:
    """A new item, last under its parent."""

    item: ItemEntry


@dataclass(frozen=True, slots=True)
class ItemChanged:
    """New values for some content fields of an item."""

    item_id: str
    content: Mapping[str, object]
    reason: str
    by_user: bool
    # The version that the new values were written for; without one, any version is right.
    expected_version: int | None = None


@dataclass(frozen=True, slots=True)
class ItemSuperseded:
    """Another item takes the place of this one."""

    item_id: str


@dataclass(frozen=True, slots=True)
class LinkAdded:
    """A new link, in place of the one that it repeats, if any."""

    link: LinkEntry


type Change = (
    ArtifactCreated
    | ArtifactChanged
    | ArtifactApproved
    | ItemAdded
    | ItemChanged
    | ItemSuperseded
    | LinkAdded
)


@dataclass(frozen=True, slots=True)
class DefinitionRules:
    """The parts of the workflow definition that the rules need, by name."""

    artifact_kinds: Mapping[str, Mapping[str, object]]
    link_types: Mapping[str, Mapping[str, object]]
    value_lists: Mapping[str, Sequence[Mapping[str, object]]]


class ChangeSet:
    """Changes that are checked and not saved yet; `entries` reads the project as they leave it.

    A change that breaks a rule raises `IntegrityError` and is left out; the changes before it
    stay.
    """

    def __init__(
        self,
        saved: EntryLookup,
        definition: DefinitionRules,
        numbers: KeyNumbers,
        new_id: Callable[[], str],
    ) -> None:
        self.entries = StagedEntryLookup(saved)
        self._definition = definition
        self._numbers = numbers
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

    def create_artifact(  # noqa: PLR0913 - the fields of an artifact
        self,
        project_id: str,
        kind: ArtifactKind,
        *,
        title: str,
        content: Mapping[str, object],
        summary: str | None = None,
        subject_id: str | None = None,
    ) -> ArtifactEntry:
        """Add an artifact; the definition may allow only one of its kind."""
        spec = self._definition.artifact_kinds.get(kind)
        if spec is None:
            msg = f"unknown artifact kind {kind}"
            raise ValueError(msg)
        if (
            spec["per_project"] == ONE_PER_PROJECT
            and self.entries.newest_artifact(project_id, kind) is not None
        ):
            _refuse([Violation(RuleName.ONE_ARTIFACT, f"the project already has a {kind}")])
        _refuse(rules.validate_content(kind, content, value_lists=self._definition.value_lists))
        artifact = ArtifactEntry(
            id=self._new_id(),
            project_id=project_id,
            kind=kind,
            title=title,
            content=dict(content),
            summary=summary,
            subject_id=subject_id,
        )
        self._changes.append(ArtifactCreated(artifact))
        return self.entries.put_artifact(artifact)

    def change_artifact(self, artifact_id: str, content: Mapping[str, object]) -> ArtifactEntry:
        """Give some content fields of an artifact new values."""
        artifact = self.entries.artifact(artifact_id)
        merged = {**artifact.content, **content}
        _refuse(
            rules.validate_content(artifact.kind, merged, value_lists=self._definition.value_lists)
        )
        self._changes.append(ArtifactChanged(artifact_id, content=dict(content)))
        return self._bump(replace(artifact, content=merged))

    def summarize_artifact(self, artifact_id: str, summary: str) -> ArtifactEntry:
        """Give an artifact a new summary."""
        artifact = self.entries.artifact(artifact_id)
        self._changes.append(ArtifactChanged(artifact_id, summary=summary))
        return self._bump(replace(artifact, summary=summary))

    def approve_artifact(self, artifact_id: str) -> ArtifactEntry:
        """Approve an artifact and its draft items."""
        artifact = self.entries.artifact(artifact_id)
        for item in self.entries.items_of(artifact_id):
            if item.review_status == ReviewStatus.DRAFT:
                self.entries.put_item(
                    replace(item, version=item.version + 1, review_status=ReviewStatus.APPROVED)
                )
        self._changes.append(ArtifactApproved(artifact_id))
        if artifact.review_status == ReviewStatus.DRAFT:
            artifact = replace(artifact, review_status=ReviewStatus.APPROVED)
        return self._bump(artifact)

    def add_item(
        self,
        artifact_id: str,
        kind: ItemKind,
        content: Mapping[str, object],
        parent_id: str | None = None,
    ) -> ItemEntry:
        """Add an item, last under its parent, with the next key of its kind."""
        artifact = self.entries.artifact(artifact_id)
        _refuse(self._problems_of_place(artifact, kind, parent_id))
        _refuse(
            rules.validate_content(
                kind,
                content,
                value_lists=self._definition.value_lists,
                plan_values=self.entries.plan_values(artifact.project_id),
            )
        )
        item = ItemEntry(
            id=self._new_id(),
            project_id=artifact.project_id,
            artifact_id=artifact_id,
            kind=kind,
            key=self._key_of(artifact, kind, content),
            content=dict(content),
            parent_id=parent_id,
        )
        self.entries.put_item(item)
        self._changes.append(ItemAdded(item))
        self._bump(artifact)
        return item

    def change_item(
        self,
        item_id: str,
        content: Mapping[str, object],
        *,
        reason: str,
        by_user: bool,
        expected_version: int | None = None,
    ) -> ItemEntry:
        """Give some content fields of an item new values. The same values change nothing.

        Only a new value has to be in the plan: an item keeps a value that the plan had before.

        With `expected_version`, an item at another version raises `StaleItemError`: somebody
        changed it after it was read. The version is checked again when the change is saved."""
        item = self.entries.item(item_id)
        if expected_version is not None and item.version != expected_version:
            raise StaleItemError(item.key, item.version, expected_version)
        merged = {**item.content, **content}
        if merged == item.content:
            return item
        new_values = {
            name: value for name, value in content.items() if value != item.content.get(name)
        }
        _refuse(
            [
                *rules.validate_content(
                    item.kind, merged, value_lists=self._definition.value_lists
                ),
                *rules.check_plan_values(
                    item.kind, new_values, self.entries.plan_values(item.project_id)
                ),
            ]
        )
        self._changes.append(ItemChanged(item_id, dict(content), reason, by_user, expected_version))
        return self._bump_item(replace(item, content=merged))

    def supersede_item(self, item_id: str) -> ItemEntry:
        """Say that another item takes the place of this one."""
        item = self.entries.item(item_id)
        self._changes.append(ItemSuperseded(item_id))
        return self._bump_item(replace(item, review_status=ReviewStatus.SUPERSEDED))

    def add_link(self, link: LinkEntry) -> None:
        """Add a link, in place of the one that it repeats, if any."""
        _refuse(self._problems_of(link))
        self.entries.put_link(link)
        self._changes.append(LinkAdded(link))

    # - helpers -
    def _bump(self, artifact: ArtifactEntry) -> ArtifactEntry:
        """The next version of an artifact."""
        return self.entries.put_artifact(replace(artifact, version=artifact.version + 1))

    def _bump_item(self, item: ItemEntry) -> ItemEntry:
        """The next version of an item, which is a next version of its artifact as well."""
        self._bump(self.entries.artifact(item.artifact_id))
        return self.entries.put_item(replace(item, version=item.version + 1))

    def _key_of(
        self, artifact: ArtifactEntry, kind: ItemKind, content: Mapping[str, object]
    ) -> str:
        if kind == "interview_message":  # noqa: PLR2004 - a kind of the definition
            if artifact.subject_id is None:
                msg = "an interview transcript needs its persona subject"
                raise ValueError(msg)
            before = self.entries.item_count(artifact.id)
            return interview_message_key(self.entries.item(artifact.subject_id).key, before + 1)
        if kind == "backlog_item":  # noqa: PLR2004 - a kind of the definition
            number = self._numbers.next_number(artifact.project_id, BACKLOG_COUNTER)
            return backlog_key(number, epic=content["item_type"] == "epic")  # noqa: PLR2004 - a value of the schema
        prefix = KEY_PREFIXES[kind]
        return key(prefix, self._numbers.next_number(artifact.project_id, prefix))

    def _problems_of_place(
        self, artifact: ArtifactEntry, kind: ItemKind, parent_id: str | None
    ) -> list[Violation]:
        """What is wrong with an item of a kind in an artifact, under a parent if any."""
        parent = None if parent_id is None else self.entries.find_item(parent_id)
        if parent_id is not None and (parent is None or parent.artifact_id != artifact.id):
            return [
                Violation(
                    RuleName.PARENT_ITEM, "the parent is not an item of the artifact", "parent_id"
                )
            ]
        return [
            *rules.check_item_in_artifact(kind, artifact.kind, self._definition.artifact_kinds),
            *rules.check_parent(None if parent is None else parent.kind, kind, artifact.kind),
            *rules.check_section_placement(artifact.kind, kind),
        ]

    def _problems_of(self, link: LinkEntry) -> list[Violation]:
        source, target = self.entries.item(link.source_id), self.entries.item(link.target_id)
        if source.project_id != target.project_id:
            return [
                Violation(
                    RuleName.LINK_ENDPOINTS, "the items are of different projects", "target_id"
                )
            ]
        problems = rules.check_link(
            rules.LinkCandidate(
                link_type=link.link_type,
                source_id=source.id,
                source_kind=source.kind,
                target_id=target.id,
                target_kind=target.kind,
            ),
            link_types=self._definition.link_types,
        )
        for side, quote, item in (
            ("source", link.source_quote, source),
            ("target", link.target_quote, target),
        ):
            if quote is not None:
                problems += rules.check_quote(
                    side,
                    quote,
                    link_type=link.link_type,
                    link_type_definition=self._definition.link_types.get(link.link_type, {}),
                    kind=item.kind,
                    content=item.content,
                )
        if self._closes_loop(source.project_id, link):
            problems.append(
                Violation(RuleName.NO_CYCLE, f"{link.link_type} would loop back", "target_id")
            )
        return problems

    def _closes_loop(self, project_id: str, new: LinkEntry) -> bool:
        if new.link_type not in ACYCLIC_LINK_TYPES:
            return False
        links = [*self.entries.links_of_type(project_id, new.link_type), new]
        return has_cycle(
            [(link.source_id, link.target_id, link.link_type) for link in links], new.link_type
        )


def _refuse(violations: list[Violation]) -> None:
    if violations:
        raise IntegrityError(violations)


__all__ = [
    "ArtifactApproved",
    "ArtifactChanged",
    "ArtifactCreated",
    "Change",
    "ChangeSet",
    "DefinitionRules",
    "ItemAdded",
    "ItemChanged",
    "ItemSuperseded",
    "LinkAdded",
]
