"""The projects of a user. Other modules read a project through the facade (`SyncProjectsFacade`
for a run that walks its steps without awaiting). The facades over a database session and the
guards of a route that names a project (`OwnedProjectSnapshot`, `OwnsProject`) are in `adapters`."""

from khoailanggraph.modules.projects.application.facade import ProjectsFacade, SyncProjectsFacade
from khoailanggraph.modules.projects.application.ports import (
    ItemCounts,
    ProjectDataEraser,
    RunOverview,
    UnfinishedRunCounts,
    UnfinishedRuns,
)
from khoailanggraph.modules.projects.application.project_snapshot import ProjectSnapshot
from khoailanggraph.modules.projects.domain.project import ProjectStatus

__all__ = [
    "ItemCounts",
    "ProjectDataEraser",
    "ProjectSnapshot",
    "ProjectStatus",
    "ProjectsFacade",
    "RunOverview",
    "SyncProjectsFacade",
    "UnfinishedRunCounts",
    "UnfinishedRuns",
]
