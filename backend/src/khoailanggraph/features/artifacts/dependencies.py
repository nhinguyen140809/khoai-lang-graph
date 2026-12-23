"""The artifact or the item that a route names by its id, for the owner of its project only."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import Depends

from khoailanggraph.features.artifacts import access
from khoailanggraph.features.artifacts.models import ArtifactItemRow, ArtifactRow
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode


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
