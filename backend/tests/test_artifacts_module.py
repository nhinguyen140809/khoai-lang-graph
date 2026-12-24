"""The rules of the artifacts that hold without a database."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from khoailanggraph.modules.artifacts import OpenReviews
from khoailanggraph.modules.artifacts.application.edit_window import check_edits_open
from khoailanggraph.shared.types.errors import AppError, ErrorCode


class FakeOpenReviews(OpenReviews):
    def __init__(self, *, allow_edits: bool) -> None:
        self._allow_edits = allow_edits
        self.asked: list[tuple[UUID, UUID]] = []

    async def allow_edits_of(self, project_id: UUID, artifact_id: UUID) -> bool:
        self.asked.append((project_id, artifact_id))
        return self._allow_edits


async def test_a_review_that_opens_the_artifact_to_edits_lets_it_change() -> None:
    reviews = FakeOpenReviews(allow_edits=True)
    project_id, artifact_id = uuid4(), uuid4()

    await check_edits_open(reviews, project_id, artifact_id)

    assert reviews.asked == [(project_id, artifact_id)]


async def test_without_such_a_review_a_change_is_refused_as_invalid_state() -> None:
    with pytest.raises(AppError) as refused:
        await check_edits_open(FakeOpenReviews(allow_edits=False), uuid4(), uuid4())

    assert refused.value.code is ErrorCode.INVALID_STATE
