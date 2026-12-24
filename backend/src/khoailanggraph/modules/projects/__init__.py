"""The projects of a user. Other modules read a project through the facade (`SyncProjectsFacade`
for a run that walks its steps without awaiting), and a route that names a project guards it
with `OwnedProjectSnapshot` or `OwnsProject`."""

from khoailanggraph.modules.projects.application.facade import ProjectsFacade, SyncProjectsFacade
from khoailanggraph.modules.projects.application.ports import (
    ItemCounts,
    RunOverview,
    UnfinishedRunCounts,
    UnfinishedRuns,
)
from khoailanggraph.modules.projects.application.project_snapshot import ProjectSnapshot
from khoailanggraph.modules.projects.domain.project import ProjectStatus
from khoailanggraph.modules.projects.infrastructure.dependencies import (
    OwnedProjectSnapshot,
    OwnsProject,
)
from khoailanggraph.modules.projects.infrastructure.facade import (
    projects_facade,
    sync_projects_facade,
)

__all__ = [
    "ItemCounts",
    "OwnedProjectSnapshot",
    "OwnsProject",
    "ProjectSnapshot",
    "ProjectStatus",
    "ProjectsFacade",
    "RunOverview",
    "SyncProjectsFacade",
    "UnfinishedRunCounts",
    "UnfinishedRuns",
    "projects_facade",
    "sync_projects_facade",
]
