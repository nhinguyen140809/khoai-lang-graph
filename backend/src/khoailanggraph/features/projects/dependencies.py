"""The project that a route names by its id, for its owner only."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import Depends

from khoailanggraph.features.projects.models import ProjectRow
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode


@raises(ErrorCode.NOT_FOUND)
async def owned_project(project_id: UUID, user: CurrentUser, db: deps.DbSession) -> ProjectRow:
    """The project of the path when the signed-in user owns it; any other id answers 404."""
    # Imported here: the projects service reads the features that take this dependency.
    from khoailanggraph.features.projects.service import get_project_row  # noqa: PLC0415

    return await get_project_row(db, project_id, user.id)


# A route that reads the project takes `OwnedProject`; one that only needs the check is marked
# `dependencies=[OwnsProject]`. The request looks the project up once for both.
OwnedProject = Annotated[ProjectRow, Depends(owned_project)]
OwnsProject = Depends(owned_project)
