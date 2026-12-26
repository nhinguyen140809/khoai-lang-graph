"""The rules of where an item may be placed: in which artifact kind, under which parent, and how
deep in the sections of its artifact. Each check returns its failures as `Violation` rows.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from khoailanggraph.modules.artifacts.domain.content.registry import (
    schema_dict,
)
from khoailanggraph.modules.artifacts.domain.errors import RuleName, Violation
from khoailanggraph.modules.artifacts.domain.kinds.links import (
    SECTION_KIND,
)

if TYPE_CHECKING:
    from collections.abc import Mapping, Sequence

    from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
    from khoailanggraph.shared.kernel.workflow_kinds import (
        ArtifactKind,
        ItemKind,
    )

MAX_SECTION_DEPTH = 4


class ArtifactKindRules(TypedDict):
    """What the rules read of an artifact kind of the workflow definition. `per_project` is a
    `PerProject` value."""

    per_project: str
    subject_item_kind: ItemKind | None
    item_kinds: list[ItemKind]


def check_item_in_artifact(
    item_kind: ItemKind,
    artifact_kind: ArtifactKind,
    artifact_kinds: Mapping[ArtifactKind, ArtifactKindRules],
) -> list[Violation]:
    """Whether an item kind lives inside an artifact kind of the definition."""
    spec = artifact_kinds.get(artifact_kind)
    if spec is not None and item_kind in spec["item_kinds"]:
        return []
    return [
        Violation(RuleName.ITEM_IN_ARTIFACT, f"{item_kind} is not an item kind of {artifact_kind}")
    ]


def check_parent(
    parent: ItemEntry | None, item_kind: ItemKind, content: Mapping[str, object]
) -> list[Violation]:
    """Whether an item may be inside its parent: a section, or an item of the same kind that the
    schema of the kind allows (`x-parent-by`), such as the epic of a user story."""
    if parent is None or parent.kind == SECTION_KIND:
        return []
    by = schema_dict(item_kind).get("x-parent-by")
    if by is not None and parent.kind == item_kind:
        needed = by["parents"].get(content.get(by["field"]))
        if needed is not None and parent.content.get(by["field"]) == needed:
            return []
    return [
        Violation(
            RuleName.PARENT_ITEM,
            f"this {item_kind} cannot be inside {parent.key}",
            path="parent_item_id",
        )
    ]


def check_item_tree(items: Sequence[ItemEntry]) -> list[Violation]:
    """Whether no item is inside itself, and no item has more than `MAX_SECTION_DEPTH` sections on
    its path from the top, itself included."""
    by_id = {item.id: item for item in items}

    def parent_of(child: ItemEntry) -> ItemEntry | None:
        return None if child.parent_id is None else by_id.get(child.parent_id)

    violations: list[Violation] = []
    for item in items:
        path = [item]
        while (parent := parent_of(path[-1])) is not None and parent not in path:
            path.append(parent)
        if parent is item:
            problem = f"{item.key} would be inside itself"
        elif sum(entry.kind == SECTION_KIND for entry in path) > MAX_SECTION_DEPTH:
            problem = f"{item.key} would be inside more than {MAX_SECTION_DEPTH} levels of sections"
        else:
            continue
        violations.append(Violation(RuleName.TREE, problem, path="parent_item_id"))
    return violations
