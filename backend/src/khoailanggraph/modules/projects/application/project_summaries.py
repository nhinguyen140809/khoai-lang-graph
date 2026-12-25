"""What the runs and the items of a project show beside it in a list: the live items of each kind,
the runs not finished, and the status that the runs roll up to."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.projects.application.ports import UnfinishedRunCounts
from khoailanggraph.modules.projects.domain.project import ProjectStatus

if TYPE_CHECKING:
    from collections.abc import Collection, Mapping, Sequence
    from datetime import datetime

    from khoailanggraph.modules.projects.application.ports import ItemCounts, RunOverview
    from khoailanggraph.modules.projects.domain.project import Project
    from khoailanggraph.modules.projects.domain.repositories import ProjectRepository
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.run_status import RunStatus

# The unfinished runs of a project whose runs are all finished.
NO_UNFINISHED_RUNS = UnfinishedRunCounts(queued=0, running=0, interrupted=0)


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectSummary:
    """A project with what its items and its runs show: the live items of each kind, the runs
    not finished, and the status that its runs roll up to."""

    project: Project
    item_counts: Mapping[str, int]
    unfinished_run_counts: UnfinishedRunCounts
    rollup_run_status: RunStatus | None


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectFilters:
    """What a project list keeps: a status, some rollup run statuses (None matches a project
    without a run) and the projects with activity after a time."""

    status: ProjectStatus = ProjectStatus.ACTIVE
    rollup_run_statuses: Collection[RunStatus | None] = ()
    last_activity_after: datetime | None = None


class ProjectSummaries:
    """The projects of an owner, each with what its runs and items show."""

    def __init__(
        self, projects: ProjectRepository, *, runs: RunOverview, items: ItemCounts
    ) -> None:
        self._projects = projects
        self._runs = runs
        self._items = items

    async def summary(self, project: Project) -> ProjectSummary:
        """The project with the counts and the status of its items and runs, read now."""
        (summary,) = await self._summaries_of([project])
        return summary

    def rollup_status_order(self) -> Sequence[RunStatus]:
        """The statuses that the runs of a project may roll up to, from the one that needs the
        user most."""
        return self._runs.rollup_status_order()

    async def summaries(self, owner_id: UserId, filters: ProjectFilters) -> list[ProjectSummary]:
        """The projects of the owner that the filters keep, the latest activity first."""
        projects = await self._projects.of_owner(
            owner_id, filters.status, filters.last_activity_after
        )
        summaries = await self._summaries_of(projects)
        if not filters.rollup_run_statuses:
            return summaries
        wanted = set(filters.rollup_run_statuses)
        return [summary for summary in summaries if summary.rollup_run_status in wanted]

    async def _summaries_of(self, projects: Sequence[Project]) -> list[ProjectSummary]:
        """The projects with the counts and the status of their items and runs, each read once
        for all the projects."""
        project_ids = [project.id for project in projects]
        item_counts = await self._items.live_item_counts(project_ids)
        unfinished = await self._runs.unfinished_run_counts(project_ids)
        rollups = await self._runs.rollup_run_statuses(project_ids)
        return [
            ProjectSummary(
                project=project,
                item_counts=item_counts.get(project.id, {}),
                unfinished_run_counts=unfinished.get(project.id, NO_UNFINISHED_RUNS),
                rollup_run_status=rollups.get(project.id),
            )
            for project in projects
        ]
