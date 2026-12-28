"""What the routes of the artifacts take from their request: the artifact or the item that a route
names by its id, for the owner of its project only, and the ports of the module."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

from khoailanggraph.modules.artifacts.application.ports import ProjectRuns, WorkflowDocuments
from khoailanggraph.modules.artifacts.application.user_document_changes import (
    UserDocumentChanges,
)
from khoailanggraph.modules.artifacts.infrastructure.read_models import access
from khoailanggraph.modules.artifacts.infrastructure.stores.document_version_store import (
    user_document_changes,
)
from khoailanggraph.modules.artifacts.infrastructure.tables import ArtifactItemRow, ArtifactRow
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.state.app_state import AppKey, state_of
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from collections.abc import Callable

    from khoailanggraph.shared.database.session_types import AsyncSession


@dataclass(frozen=True, slots=True, kw_only=True)
class ArtifactPorts:
    """The ports of the artifacts that the composition root fills: the runs of a project over
    the session of a request, and the documents of the workflow definition in use."""

    project_runs: Callable[[AsyncSession], ProjectRuns]
    workflow_documents: WorkflowDocuments


ARTIFACT_PORTS: AppKey[ArtifactPorts] = AppKey("artifact_ports")


def project_runs(request: Request, db: deps.DbSession) -> ProjectRuns:
    """The runs of a project, read with the session of the request."""
    return state_of(request.app, ARTIFACT_PORTS).project_runs(db)


def workflow_documents(request: Request) -> WorkflowDocuments:
    """The documents of the workflow definition in use."""
    return state_of(request.app, ARTIFACT_PORTS).workflow_documents


@raises(ErrorCode.NOT_FOUND)
async def owned_artifact(
    artifact_id: ArtifactId, user: CurrentUser, db: deps.DbSession
) -> ArtifactRow:
    """The live artifact of the path in a project of the signed-in user."""
    return await access.owned_artifact(db, artifact_id, user.id)


@raises(ErrorCode.NOT_FOUND)
async def owned_item(item_id: ItemId, user: CurrentUser, db: deps.DbSession) -> ArtifactItemRow:
    """The live item of the path in a project of the signed-in user."""
    return await access.owned_item(db, item_id, user.id)


@raises(ErrorCode.NOT_FOUND)
async def owned_item_or_deleted(
    item_id: ItemId, user: CurrentUser, db: deps.DbSession
) -> ArtifactItemRow:
    """The item of the path in a project of the signed-in user, also when it was deleted: its
    history and its old versions stay readable."""
    return await access.owned_item(db, item_id, user.id, deleted=True)


# A type for a route that reads the row, a mark for one that only needs the check.
OwnedArtifact = Annotated[ArtifactRow, Depends(owned_artifact)]
OwnsArtifact = Depends(owned_artifact)
OwnedItem = Annotated[ArtifactItemRow, Depends(owned_item)]
OwnedItemOrDeleted = Annotated[ArtifactItemRow, Depends(owned_item_or_deleted)]
OwnsItemOrDeleted = Depends(owned_item_or_deleted)
ProjectRunsOf = Annotated[ProjectRuns, Depends(project_runs)]


def user_document_changes_of(db: deps.DbSession, runs: ProjectRunsOf) -> UserDocumentChanges:
    """The restores and the deletions of the signed-in user, in the transaction of the request."""
    return user_document_changes(db, runs)


UserDocumentChangesOf = Annotated[UserDocumentChanges, Depends(user_document_changes_of)]
WorkflowDocumentsOf = Annotated[WorkflowDocuments, Depends(workflow_documents)]
