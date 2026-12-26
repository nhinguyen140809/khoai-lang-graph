"""What a user changes in the documents of a project: a restore of an old version and a deletion
of an item. Each applies only while no run of the project is queued or running, so that no step
reads or writes the document at the same time, and only from the version that the user read."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.artifacts.domain import messages
from khoailanggraph.shared.types.errors import invalid_state, version_conflict

if TYPE_CHECKING:
    from khoailanggraph.modules.artifacts.application.ports import ProjectRuns
    from khoailanggraph.modules.artifacts.domain.change_sets.versioned_entries import (
        VersionedEntryKind,
    )
    from khoailanggraph.shared.kernel.aggregate_ids import ProjectId


async def check_no_step_runs(project_runs: ProjectRuns, project_id: ProjectId) -> None:
    """Refuse with `invalid_state` a change while a run of the project is queued or running."""
    if await project_runs.has_queued_or_running_run(project_id):
        raise invalid_state(messages.STEP_MAY_RUN)


def check_read_version(what: VersionedEntryKind, stored_version: int, if_match: str) -> None:
    """Refuse with `version_conflict` a change made from another version than the stored one;
    `if_match` is the version that the user read, quoted or not."""
    if if_match.strip().strip('"') != str(stored_version):
        raise version_conflict(messages.AT_VERSION.format(what=what, version=stored_version))
