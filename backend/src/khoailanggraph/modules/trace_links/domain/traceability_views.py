"""The shapes of the traceability views of a project: the matrix and the coverage."""

from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.shared.kernel.workflow_kinds import ItemKind, LinkType


class ItemSummary(TypedDict):
    """An item as a cell or a list of the views shows it."""

    item_id: str
    key: str
    kind: ItemKind
    title: str


# The cells of one row of the matrix: the items of each column, keyed by column.
type Cells = dict[str, list[ItemSummary]]


class MatrixColumn(TypedDict):
    """A column of the matrix: one level of the chain, or the interview, and the kinds it holds."""

    key: str
    title: str
    kinds: list[ItemKind]


class MatrixRow(TypedDict):
    """One chain of the matrix, from the top of the derivation down to the interview."""

    cells: Cells


class Matrix(TypedDict):
    """The rows of the chains of a project, under the columns that the definition gives."""

    columns: list[MatrixColumn]
    rows: list[MatrixRow]


class ChangedTarget(TypedDict):
    """A target of a link that changed after the link was made."""

    target: ItemSummary
    link_type: LinkType
    made_from_version: int
    current_version: int


class ItemWithChangedTargets(ItemSummary):
    """An item whose links lead to targets that changed after the links were made."""

    changed_targets: list[ChangedTarget]


class CoverageGap(TypedDict):
    """The items that need attention for one reason, and the words that say why."""

    key: str
    title: str
    description: str
    items: Sequence[ItemSummary]


class Coverage(TypedDict):
    """The items that need attention, one list for each reason."""

    gaps: list[CoverageGap]
