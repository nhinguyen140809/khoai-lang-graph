"""What the routes of the artifacts take from their request: the artifact or the item that a route
names by its id, for the owner of its project only, and the ports of the module."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from khoailanggraph.modules.artifacts.application.ports import (
    OpenReviews,
    TraceLinkStore,
    WorkflowDocuments,
)
from khoailanggraph.modules.artifacts.infrastructure import access
from khoailanggraph.modules.artifacts.infrastructure.change_store import ArtifactUnitOfWork
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.platform.app_state import AppKey, state_of
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactPorts:
    """The ports of the artifacts that the composition root fills: the reviews over the session of
    a request, the trace links over the synchronous session that a change of the artifacts is
    saved with, and the documents of the workflow definition in use."""

    open_reviews: Callable[[AsyncSession], OpenReviews]
    trace_link_store: Callable[[Session], TraceLinkStore]
    workflow_documents: WorkflowDocuments


ARTIFACT_PORTS: AppKey[ArtifactPorts] = AppKey("artifact_ports")


def open_reviews(request: Request, db: deps.DbSession) -> OpenReviews:
    """The reviews that wait for the user, read with the session of the request."""
    return state_of(request.app, ARTIFACT_PORTS).open_reviews(db)


def unit_of_work_of(request: Request) -> Callable[[Session], ArtifactUnitOfWork]:
    """How a change of the artifacts is made over its own synchronous session."""
    ports = state_of(request.app, ARTIFACT_PORTS)
    return lambda session: ArtifactUnitOfWork(
        session, ports.trace_link_store(session), ports.workflow_documents
    )


def workflow_documents(request: Request) -> WorkflowDocuments:
    """The documents of the workflow definition in use."""
    return state_of(request.app, ARTIFACT_PORTS).workflow_documents


@raises(ErrorCode.NOT_FOUND)
async def owned_artifact(artifact_id: UUID, user: CurrentUser, db: deps.DbSession) -> ArtifactRow:
    """The live artifact of the path in a project of the signed-in user."""
    return await access.owned_artifact(db, artifact_id, user.id)


@raises(ErrorCode.NOT_FOUND)
async def owned_item(item_id: UUID, user: CurrentUser, db: deps.DbSession) -> ArtifactItemRow:
    """The live item of the path in a project of the signed-in user."""
    return await access.owned_item(db, item_id, user.id)


@raises(ErrorCode.NOT_FOUND)
async def owned_item_or_deleted(
    item_id: UUID, user: CurrentUser, db: deps.DbSession
) -> ArtifactItemRow:
    """The item of the path in a project of the signed-in user, also when it was deleted: its
    history and its old versions stay readable."""
    return await access.owned_item(db, item_id, user.id, deleted=True)


# A type for a route that reads the row, a mark for one that only needs the check.
OwnedArtifact = Annotated[ArtifactRow, Depends(owned_artifact)]
OwnsArtifact = Depends(owned_artifact)
OwnedItem = Annotated[ArtifactItemRow, Depends(owned_item)]
OwnsItem = Depends(owned_item)
OwnedItemOrDeleted = Annotated[ArtifactItemRow, Depends(owned_item_or_deleted)]
OwnsItemOrDeleted = Depends(owned_item_or_deleted)
Reviews = Annotated[OpenReviews, Depends(open_reviews)]
UnitOfWorkOf = Annotated[Callable[[Session], ArtifactUnitOfWork], Depends(unit_of_work_of)]
WorkflowDocumentsOf = Annotated[WorkflowDocuments, Depends(workflow_documents)]
