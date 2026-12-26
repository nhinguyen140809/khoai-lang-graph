"""The adapters of the projects, for the infrastructure of the other modules and the composition
roots: the facades over the database session of the caller, awaited or not, and the guards of a
route that names a project."""

from khoailanggraph.modules.projects.infrastructure.dependencies import (
    OwnedProjectSnapshot,
    OwnsProject,
)
from khoailanggraph.modules.projects.infrastructure.facade import (
    projects_facade,
    sync_projects_facade,
)

__all__ = [
    "OwnedProjectSnapshot",
    "OwnsProject",
    "projects_facade",
    "sync_projects_facade",
]
