"""What the project routes take from their request: the operations of the projects over the
database session of the request, and the project that a route names by its id."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

from khoailanggraph.modules.accounts.adapters import accounts_facade
from khoailanggraph.modules.projects.application.project_access import ProjectAccess
from khoailanggraph.modules.projects.application.project_snapshot import ProjectSnapshot
from khoailanggraph.modules.projects.application.project_summaries import ProjectSummaries
from khoailanggraph.modules.projects.application.projects import ProjectChangeRules, Projects
from khoailanggraph.modules.projects.domain.project import Project
from khoailanggraph.modules.projects.infrastructure.repositories import SqlProjectRepository
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.state.app_state import AppKey, state_of
from khoailanggraph.shared.ids.random_ids import new_id
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.time.system_clock import utcnow
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from khoailanggraph.modules.projects.application.ports import (
        AgentRoles,
        ItemCounts,
        ProjectDataEraser,
        RunDefaultsRules,
        RunOverview,
        UnfinishedRuns,
    )
    from khoailanggraph.shared.database.session_types import AsyncSession


# Builds the eraser of a module over the database session of a deletion.
type ProjectDataEraserFactory = Callable[[AsyncSession], ProjectDataEraser]


@dataclass(frozen=True, slots=True, kw_only=True)
class ProjectPorts:
    """The ports of the projects that the composition root fills: the runs and the items of a
    project, each built over the database session of a request, and the rules of the workflow
    that a project follows."""

    run_overview: Callable[[AsyncSession], RunOverview]
    unfinished_runs: Callable[[AsyncSession], UnfinishedRuns]
    item_counts: Callable[[AsyncSession], ItemCounts]
    # The erasers of the data of a project, in the order in which they run: a module whose rows
    # refer to the rows of another module comes first.
    data_erasers: Sequence[ProjectDataEraserFactory]
    run_defaults_rules: RunDefaultsRules
    agent_roles: AgentRoles


PROJECT_PORTS: AppKey[ProjectPorts] = AppKey("project_ports")


def user_projects(request: Request, db: deps.DbSession) -> Projects:
    """Creating, changing and deleting the projects of the users."""
    ports = state_of(request.app, PROJECT_PORTS)
    return Projects(
        SqlProjectRepository(db),
        runs=ports.unfinished_runs(db),
        data_erasers=[erase(db) for erase in ports.data_erasers],
        default_output_language=accounts_facade(db).default_output_language,
        change_rules=ProjectChangeRules(
            run_defaults_rules=ports.run_defaults_rules, agent_roles=ports.agent_roles
        ),
        clock=utcnow,
        new_id=new_id,
    )


def project_summaries(request: Request, db: deps.DbSession) -> ProjectSummaries:
    """The projects of the users, each with what its runs and items show."""
    ports = state_of(request.app, PROJECT_PORTS)
    return ProjectSummaries(
        SqlProjectRepository(db), runs=ports.run_overview(db), items=ports.item_counts(db)
    )


@raises(ErrorCode.NOT_FOUND)
async def owned_project(project_id: ProjectId, user: CurrentUser, db: deps.DbSession) -> Project:
    """The project of the path when the signed-in user owns it; any other id answers 404."""
    return await ProjectAccess(SqlProjectRepository(db)).open_project(project_id, user.id)


UserProjects = Annotated[Projects, Depends(user_projects)]
UserProjectSummaries = Annotated[ProjectSummaries, Depends(project_summaries)]
# A route of the projects that reads or changes the project takes `OwnedProject`; a route of
# another module that reads it takes `OwnedProjectSnapshot`, and one that only needs the check is
# marked `dependencies=[OwnsProject]`. The request looks the project up once for all of them.
OwnedProject = Annotated[Project, Depends(owned_project)]
OwnsProject = Depends(owned_project)


def owned_project_snapshot(project: OwnedProject) -> ProjectSnapshot:
    """The project of the path, as another module reads it."""
    return ProjectSnapshot.of(project)


OwnedProjectSnapshot = Annotated[ProjectSnapshot, Depends(owned_project_snapshot)]
