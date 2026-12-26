"""The outline of the items of an artifact: how they are numbered and ordered, and the title that
each one is shown by."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import select

from khoailanggraph.modules.artifacts.domain.kinds.kind_layouts import layout_of
from khoailanggraph.modules.artifacts.infrastructure.tables import (
    ArtifactItemRow,
)
from khoailanggraph.shared.database.json_bytes import read_object
from khoailanggraph.shared.kernel.workflow_kinds import ItemKind

if TYPE_CHECKING:
    from collections.abc import Mapping

    from sqlalchemy.ext.asyncio import AsyncSession

    from khoailanggraph.modules.artifacts.domain.entries import ItemEntry
    from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId


def outline_of(rows: list[ArtifactItemRow]) -> dict[ItemId, tuple[str, int]]:
    """The outline number and depth of each item of one artifact.

    The number is the position of the item among its siblings, joined with the numbers of its
    ancestors (`3.2.1`); an artifact without sections numbers its items `1`, `2`, ... An item
    whose parent is not among `rows` counts as top level.
    """
    present = {row.id for row in rows}
    children: dict[ItemId | None, list[ArtifactItemRow]] = {}
    for row in rows:
        parent = row.parent_item_id if row.parent_item_id in present else None
        children.setdefault(parent, []).append(row)
    for siblings in children.values():
        siblings.sort(key=lambda row: (row.position, row.key))
    numbering: dict[ItemId, tuple[str, int]] = {}

    def walk(parent: ItemId | None, prefix: str, depth: int) -> None:
        for index, row in enumerate(children.get(parent, []), start=1):
            number = f"{prefix}{index}"
            numbering[row.id] = (number, depth)
            walk(row.id, f"{number}.", depth + 1)

    walk(None, "", 1)
    return numbering


def outline_in_order(rows: list[ArtifactItemRow]) -> list[ArtifactItemRow]:
    """The items of one artifact in outline order: a section, then what it contains."""
    numbering = outline_of(rows)

    def order(row: ArtifactItemRow) -> tuple[int, ...]:
        return tuple(int(part) for part in numbering[row.id][0].split("."))

    return sorted(rows, key=order)


async def numbering_of(
    session: AsyncSession, artifact_ids: set[ArtifactId]
) -> dict[ItemId, tuple[str, int]]:
    """The outline of every artifact in `artifact_ids`, from their live items."""
    if not artifact_ids:
        return {}
    rows = (
        await session.scalars(
            select(ArtifactItemRow).where(
                ArtifactItemRow.artifact_id.in_(artifact_ids),
                ArtifactItemRow.deleted_at.is_(None),
            )
        )
    ).all()
    by_artifact: dict[ArtifactId, list[ArtifactItemRow]] = {}
    for row in rows:
        by_artifact.setdefault(row.artifact_id, []).append(row)
    numbering: dict[ItemId, tuple[str, int]] = {}
    for items in by_artifact.values():
        numbering |= outline_of(items)
    return numbering


def item_title(row: ArtifactItemRow) -> str:
    """What an item is called: its title field, else its key."""
    return _title_or_key(
        layout_of(ItemKind(row.kind)).title_field, read_object(row.content_json), str(row.key)
    )


def entry_title(item: ItemEntry) -> str:
    """What the item of an entry is called: its title field, else its key."""
    return _title_or_key(layout_of(item.kind).title_field, item.content, item.key)


def _title_or_key(title_field: str | None, content: Mapping[str, object], key: str) -> str:
    value = None if title_field is None else content.get(title_field)
    return value if isinstance(value, str) and value.strip() else key
