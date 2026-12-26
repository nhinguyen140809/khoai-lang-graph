"""The integrity rules, asked about the entries of a project.

The rule modules (`content_rules`, `placement_rules`, `link_rules`) hold each rule as a pure
function. Here the data that a rule needs is read from the entries and from the workflow definition,
and the rules of one change are put together. Every method returns the rules that the change would
break.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID

from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
from khoailanggraph.modules.artifacts.domain.errors import RuleName, Violation
from khoailanggraph.modules.artifacts.domain.kinds.links import SUPERSEDES, has_cycle, is_acyclic
from khoailanggraph.modules.artifacts.domain.rules import content_rules, link_rules, placement_rules
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId, ProjectId

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.entries import ArtifactEntry, LinkEntry
    from khoailanggraph.modules.artifacts.domain.kinds.links import LinkTypeRules, QuoteSide
    from khoailanggraph.modules.artifacts.domain.rules.content_rules import ListedValue
    from khoailanggraph.modules.artifacts.domain.rules.placement_rules import ArtifactKindRules
    from khoailanggraph.modules.artifacts.domain.staged_entries import StagedEntryLookup
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType

# What an item is called in the rules before it has an id and a key. Its id is the nil UUID,
# which no saved item has.
NEW_ITEM = "the new item"
NEW_ITEM_ID = ItemId(UUID(int=0))


class PerProject(StrEnum):
    """How many artifacts of a kind a project may have, as the definition says it."""

    ONE = "one"
    ONE_PER_SUBJECT = "one_per_subject"
    MANY = "many"


@dataclass(frozen=True, slots=True)
class DefinitionRules:
    """The parts of the workflow definition that the rules need, by name."""

    artifact_kinds: Mapping[ArtifactKind, ArtifactKindRules]
    link_types: Mapping[LinkType, LinkTypeRules]
    value_lists: Mapping[str, Sequence[ListedValue]]


class EntryRules:
    """What a change of the entries would break."""

    def __init__(self, entries: StagedEntryLookup, definition: DefinitionRules) -> None:
        self._entries = entries
        self._definition = definition

    # - artifacts -
    def of_new_artifact(
        self,
        project_id: ProjectId,
        kind: ArtifactKind,
        content: Mapping[str, object],
        subject_id: ItemId | None,
    ) -> list[Violation]:
        """A new artifact: how many of its kind there may be, what it is about, and its content."""
        spec = self._definition.artifact_kinds[kind]
        problems = self._of_subject(project_id, spec.get("subject_item_kind"), subject_id)
        if problems:
            return problems
        per_project = PerProject(str(spec["per_project"]))
        about = subject_id if per_project == PerProject.ONE_PER_SUBJECT else None
        if per_project != PerProject.MANY and self._entries.newest_artifact(
            project_id, kind, about
        ):
            return [Violation(RuleName.ONE_ARTIFACT, f"there already is a {kind}")]
        return self._of_content(project_id, kind, content, content)

    def of_artifact_content(
        self, artifact: ArtifactEntry, new_values: Mapping[str, object]
    ) -> list[Violation]:
        """New values for some fields of an artifact."""
        content = {**artifact.content, **new_values}
        return self._of_content(artifact.project_id, artifact.kind, content, new_values)

    # - items -
    def of_new_item(
        self,
        artifact: ArtifactEntry,
        kind: ItemKind,
        content: Mapping[str, object],
        parent_id: ItemId | None,
    ) -> list[Violation]:
        """A new item: where it goes, and its content."""
        return placement_rules.check_item_in_artifact(
            kind, artifact.kind, self._definition.artifact_kinds
        ) or [
            *self._of_place(
                ItemEntry(
                    NEW_ITEM_ID,
                    artifact.project_id,
                    artifact.id,
                    kind,
                    NEW_ITEM,
                    content,
                    parent_id,
                )
            ),
            *self._of_content(artifact.project_id, kind, content, content),
        ]

    def of_item_change(self, item: ItemEntry, new_values: Mapping[str, object]) -> list[Violation]:
        """New values for some fields of an item: only what happened to it may change."""
        words = new_values.keys() - content_rules.lifecycle_fields(item.kind)
        if words:
            fields = ", ".join(sorted(words))
            return [Violation(RuleName.KEEPS_WORDS, f"{item.key} keeps its {fields}", "content")]
        content = {**item.content, **new_values}
        return self.of_current(item) + self._of_content(
            item.project_id, item.kind, content, new_values
        )

    def of_move(self, item: ItemEntry, parent_id: ItemId | None) -> list[Violation]:
        """An item with everything inside it goes under another parent, or to the top."""
        return self.of_current(item) or self._of_place(replace(item, parent_id=parent_id))

    def _of_place(self, placed: ItemEntry) -> list[Violation]:
        """An item where it would stand: its parent takes it, and the tree stays a tree."""
        others = [
            entry for entry in self._entries.items_of(placed.artifact_id) if entry.id != placed.id
        ]
        return self._of_parent(
            placed.artifact_id, placed.kind, placed.content, placed.parent_id
        ) or placement_rules.check_item_tree([*others, placed])

    @staticmethod
    def of_current(item: ItemEntry) -> list[Violation]:
        """An item that was superseded is history: nothing of it changes any more."""
        if item.review_status != ReviewStatus.SUPERSEDED:
            return []
        return [Violation(RuleName.CURRENT_ITEM, f"{item.key} was superseded")]

    # - links -
    def of_link(self, link: LinkEntry) -> list[Violation]:
        """A new link between two items."""
        source = self._entries.find_item(link.source_id)
        target = self._entries.find_item(link.target_id)
        if source is None or target is None:
            missing = "source_item_id" if source is None else "target_item_id"
            return [Violation(RuleName.LINK_ENDPOINTS, "there is no such item", missing)]
        if source.project_id != target.project_id:
            problem = "the items are of different projects"
            return [Violation(RuleName.LINK_ENDPOINTS, problem, "target_item_id")]
        problems = self.of_current(source)
        if link.link_type != SUPERSEDES:
            # Two items may both take the place of one, which the first of them superseded.
            problems += self.of_current(target)
        problems += link_rules.check_link(
            link_rules.LinkCandidate(
                link_type=link.link_type,
                source_id=source.id,
                source_kind=source.kind,
                target_id=target.id,
                target_kind=target.kind,
            ),
            link_types=self._definition.link_types,
        )
        problems += self._of_quotes(link, source, target)
        if self._closes_loop(source.project_id, link):
            problem = f"{link.link_type} would loop back"
            problems.append(Violation(RuleName.NO_CYCLE, problem, "target_item_id"))
        return problems

    # - helpers -
    def _of_subject(
        self, project_id: ProjectId, needed_kind: object, subject_id: ItemId | None
    ) -> list[Violation]:
        """What an artifact is about: an item of the kind that the definition names, or nothing."""
        if needed_kind is None and subject_id is None:
            return []
        subject = None if subject_id is None else self._entries.find_item(subject_id)
        if needed_kind is None:
            problem = "an artifact of this kind is about no item"
        elif subject is None or (subject.project_id, subject.kind) != (project_id, needed_kind):
            problem = f"an artifact of this kind is about a {needed_kind} of the project"
        else:
            return self.of_current(subject)
        return [Violation(RuleName.SUBJECT_ITEM, problem, "subject_item_id")]

    def _of_parent(
        self,
        artifact_id: ArtifactId,
        kind: ItemKind,
        content: Mapping[str, object],
        parent_id: ItemId | None,
    ) -> list[Violation]:
        if parent_id is None:
            return []
        parent = self._entries.find_item(parent_id)
        if parent is None or parent.artifact_id != artifact_id:
            problem = "the parent is not an item of the artifact"
            return [Violation(RuleName.PARENT_ITEM, problem, "parent_item_id")]
        return self.of_current(parent) or placement_rules.check_parent(parent, kind, content)

    def _of_content(
        self,
        project_id: ProjectId,
        kind: ArtifactKind | ItemKind,
        content: Mapping[str, object],
        new_values: Mapping[str, object],
    ) -> list[Violation]:
        """The whole content follows the schema. Only a new value has to be one that the project
        offers now: a value that was offered before stays."""
        offered = self._entries.offered_values(project_id, content_rules.value_references(kind))
        return [
            *content_rules.validate_content(
                kind, content, value_lists=self._definition.value_lists
            ),
            *content_rules.check_plan_values(kind, new_values, offered),
        ]

    def _of_quotes(self, link: LinkEntry, source: ItemEntry, target: ItemEntry) -> list[Violation]:
        link_type_rules = self._definition.link_types.get(link.link_type)
        ends: tuple[tuple[QuoteSide, str | None, ItemEntry], ...] = (
            ("source", link.source_quote, source),
            ("target", link.target_quote, target),
        )
        return [
            problem
            for side, quote, item in ends
            if quote is not None
            for problem in link_rules.check_quote(
                side,
                quote,
                link_type=link.link_type,
                link_type_rules=link_type_rules,
                kind=item.kind,
                content=item.content,
            )
        ]

    def _closes_loop(self, project_id: ProjectId, new: LinkEntry) -> bool:
        if not is_acyclic(new.link_type, self._definition.link_types):
            return False
        links = [*self._entries.links_of_type(project_id, new.link_type), new]
        return has_cycle(
            [(link.source_id, link.target_id, link.link_type) for link in links], new.link_type
        )


__all__ = ["DefinitionRules", "EntryRules"]
