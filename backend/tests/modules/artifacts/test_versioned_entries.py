"""The rules of a restore and a deletion of the entries of a document."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

import pytest

from khoailanggraph.modules.artifacts.domain.change_sets.versioned_entries import (
    ItemVersionContent,
    VersionedItem,
)
from khoailanggraph.modules.artifacts.domain.statuses import ReviewStatus
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId
from khoailanggraph.shared.types.errors import AppError, ErrorCode

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def _item(parent_id: ItemId | None = None) -> VersionedItem:
    return VersionedItem(
        id=ItemId(uuid4()),
        artifact_id=ArtifactId(uuid4()),
        content={"text": "now"},
        position=2,
        parent_id=parent_id,
        review_status=ReviewStatus.DRAFT,
        version=3,
    )


def test_a_section_that_holds_live_items_is_not_deleted() -> None:
    section = _item()

    with pytest.raises(AppError) as raised:
        section.delete(NOW, [_item(parent_id=section.id)])

    assert (raised.value.code, section.is_deleted()) == (ErrorCode.INVALID_STATE, False)


def test_a_deleted_item_comes_back_as_its_old_version() -> None:
    parent = _item()
    item = _item(parent_id=parent.id)
    item.delete(NOW, [])
    then = ItemVersionContent(
        content={"text": "then"},
        position=None,
        parent_id=parent.id,
        review_status=ReviewStatus.APPROVED,
    )

    item.bring_back(then, {parent.id})

    assert (item.is_deleted(), item.content, item.position, item.parent_id, item.review_status) == (
        False,
        {"text": "then"},
        2,
        parent.id,
        ReviewStatus.APPROVED,
    )


def test_an_item_whose_old_parent_is_gone_comes_back_at_the_top_level() -> None:
    item = _item()
    then = ItemVersionContent(content={}, position=1, parent_id=ItemId(uuid4()), review_status=None)

    item.bring_back(then, set())

    assert (item.parent_id, item.position) == (None, 1)
