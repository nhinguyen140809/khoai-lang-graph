"""What the file of an export is made from: the documents of the project that its template takes,
each with its items numbered as the outline of the file runs, and the traceability matrix of the
project."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId
    from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind

# What joins the number of an item to the numbers of the items that contain it, as in `1.2`.
OUTLINE_SEPARATOR = "."


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceArtifact:
    """An artifact at its current version. `content` holds the fields of its kind."""

    id: ArtifactId
    kind: ArtifactKind
    title: str
    summary: str | None
    version: int
    content: Mapping[str, object]


@dataclass(frozen=True, slots=True, kw_only=True)
class SourceItem:
    """An item at its current version. A superseded item was replaced by a newer one and is kept
    only as history."""

    id: ItemId
    parent_id: ItemId | None
    key: str
    kind: ItemKind
    content: Mapping[str, object]
    is_superseded: bool


@dataclass(frozen=True, slots=True)
class SourceDocument:
    """An artifact with its live items in outline order: a section, then what it contains."""

    artifact: SourceArtifact
    items: tuple[SourceItem, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class NumberedItem:
    """An item with its number in the file (`1`, `1.2`) and its depth, from 1 for the top level."""

    item: SourceItem
    outline_number: str
    depth: int


@dataclass(frozen=True, slots=True)
class ExportDocument:
    """An artifact as the file shows it, with the items that the file prints, numbered."""

    artifact: SourceArtifact
    items: tuple[NumberedItem, ...]

    @classmethod
    def of(cls, source: SourceDocument) -> ExportDocument:
        """The document without its superseded items, the others numbered over themselves.

        A superseded item is history: the newer one that replaced it says what the document stands
        for, and printing both reads as the same thing twice.
        """
        kept = [item for item in source.items if not item.is_superseded]
        return cls(source.artifact, numbered_in_outline(kept))


def numbered_in_outline(items: Iterable[SourceItem]) -> tuple[NumberedItem, ...]:
    """The items, in the order given, numbered over themselves: `1`, `2`, then `1.1` for the first
    item inside `1`.

    The number is what a reader counts, not the identity of the item (its key is): an item left
    out of the file leaves no gap, so the fourth requirement of a file reads as 4. An item whose
    parent is not among the items counts as top level.
    """
    ordered = list(items)
    present = {item.id for item in ordered}
    children: dict[ItemId | None, list[SourceItem]] = {}
    for item in ordered:
        parent = item.parent_id if item.parent_id in present else None
        children.setdefault(parent, []).append(item)
    numbering: dict[ItemId, tuple[str, int]] = {}

    def walk(parent: ItemId | None, prefix: str, depth: int) -> None:
        for index, item in enumerate(children.get(parent, []), start=1):
            number = f"{prefix}{index}"
            numbering[item.id] = (number, depth)
            walk(item.id, f"{number}{OUTLINE_SEPARATOR}", depth + 1)

    walk(None, "", 1)
    return tuple(
        NumberedItem(item=item, outline_number=numbering[item.id][0], depth=numbering[item.id][1])
        for item in ordered
    )


@dataclass(frozen=True, slots=True)
class MatrixColumn:
    """A level of the traceability matrix, such as the requirements."""

    key: str
    title: str


@dataclass(frozen=True, slots=True)
class MatrixEntry:
    """An item in a cell of the matrix: its key and its title."""

    key: str
    title: str


@dataclass(frozen=True, slots=True)
class MatrixRow:
    """One chain of the matrix: the items of each level, by the key of the column."""

    cells: Mapping[str, tuple[MatrixEntry, ...]]


@dataclass(frozen=True, slots=True)
class TraceabilityMatrix:
    """The chains of a project from the top of the derivation down to the evidence, one row each."""

    columns: tuple[MatrixColumn, ...]
    rows: tuple[MatrixRow, ...]


@dataclass(frozen=True, slots=True, kw_only=True)
class ExportContent:
    """What the file of an export draws on: the project, the documents of the template and, for a
    template that shows it, the matrix."""

    project_name: str
    template_title: str
    documents: tuple[ExportDocument, ...]
    matrix: TraceabilityMatrix | None = None
