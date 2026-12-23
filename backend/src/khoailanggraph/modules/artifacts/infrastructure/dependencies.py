"""What the routes of the artifacts take from their request: the artifact or the item that a route
names by its id, for the owner of its project only, and the ports of the module."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import Depends, Request

from khoailanggraph.modules.artifacts.application.ports import OpenReviews
from khoailanggraph.modules.artifacts.infrastructure import access
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.platform.app_state import AppKey, state_of
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy.ext.asyncio import AsyncSession


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactPorts:
    """The ports of the artifacts that the composition root fills, each built over the database
    session of a request."""

    open_reviews: Callable[[AsyncSession], OpenReviews]


ARTIFACT_PORTS: AppKey[ArtifactPorts] = AppKey("artifact_ports")


def open_reviews(request: Request, db: deps.DbSession) -> OpenReviews:
    """The reviews that wait for the user, read with the session of the request."""
    return state_of(request.app, ARTIFACT_PORTS).open_reviews(db)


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
