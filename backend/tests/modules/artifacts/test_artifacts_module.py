"""The rules of the artifacts that hold without a database."""

from __future__ import annotations

from uuid import UUID, uuid4

import pytest

from khoailanggraph.modules.artifacts import ProjectRuns
from khoailanggraph.modules.artifacts.application.user_changes import (
    check_no_step_runs,
    check_read_version,
)
from khoailanggraph.modules.artifacts.domain.change_sets.versioned_entries import VersionedEntryKind
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId
from khoailanggraph.shared.types.errors import AppError, ErrorCode


class FakeProjectRuns(ProjectRuns):
    def __init__(self, *, moving: bool) -> None:
        self._moving = moving
        self.asked: list[UUID] = []

    async def has_queued_or_running_run(self, project_id: ProjectId) -> bool:
        self.asked.append(project_id)
        return self._moving


async def test_a_user_changes_a_document_while_no_run_of_the_project_is_queued_or_running() -> None:
    runs = FakeProjectRuns(moving=False)
    project_id = ProjectId(uuid4())

    await check_no_step_runs(runs, project_id)

    assert runs.asked == [project_id]


async def test_a_change_while_a_run_is_queued_or_running_is_refused_as_invalid_state() -> None:
    with pytest.raises(AppError) as refused:
        await check_no_step_runs(FakeProjectRuns(moving=True), ProjectId(uuid4()))

    assert refused.value.code is ErrorCode.INVALID_STATE


@pytest.mark.parametrize("if_match", ["3", '"3"', ' "3" '])
def test_a_change_from_the_stored_version_goes_through(if_match: str) -> None:
    check_read_version(VersionedEntryKind.ITEM, 3, if_match)


@pytest.mark.parametrize("if_match", ["2", '"4"', "v3", ""])
def test_a_change_from_another_version_is_refused_as_version_conflict(if_match: str) -> None:
    with pytest.raises(AppError) as refused:
        check_read_version(VersionedEntryKind.ITEM, 3, if_match)

    assert refused.value.code is ErrorCode.VERSION_CONFLICT
