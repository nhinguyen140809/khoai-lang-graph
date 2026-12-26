"""What the routes of the trace links take from their request: the operations of the module over
the session of the request, the checks that the user may reach the item or the artifact of the
path, and the port of the module."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated

from fastapi import Depends, Request

from khoailanggraph.modules.artifacts.adapters import item_access, item_directory
from khoailanggraph.modules.trace_links.application.traceability import Traceability
from khoailanggraph.modules.trace_links.infrastructure.link_reads import SqlTraceLinkReadRepository
from khoailanggraph.shared.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.http.state.app_state import AppKey, state_of
from khoailanggraph.shared.kernel.aggregate_ids import ArtifactId, ItemId  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

if TYPE_CHECKING:
    from khoailanggraph.modules.trace_links.application.ports import WorkflowLinkTypes
    from khoailanggraph.shared.database.session_types import AsyncSession


@dataclass(frozen=True, slots=True, kw_only=True)
class TraceLinkPorts:
    """The port of the trace links that the composition root fills: the link types of the
    workflow in use."""

    link_types: WorkflowLinkTypes


TRACE_LINK_PORTS: AppKey[TraceLinkPorts] = AppKey("trace_link_ports")


def build_traceability(db: AsyncSession, link_types: WorkflowLinkTypes) -> Traceability:
    """The reads of the trace links over the session `db` of the caller."""
    return Traceability(item_directory(db), SqlTraceLinkReadRepository(db), link_types)


def traceability(request: Request, db: deps.DbSession) -> Traceability:
    """The reads of the trace links over the session of the request."""
    return build_traceability(db, state_of(request.app, TRACE_LINK_PORTS).link_types)


@raises(ErrorCode.NOT_FOUND)
async def open_artifact(artifact_id: ArtifactId, user: CurrentUser, db: deps.DbSession) -> None:
    """The live artifact of the path is in a project of the signed-in user."""
    await item_access(db).check_artifact_open(artifact_id, user.id)


@raises(ErrorCode.NOT_FOUND)
async def open_item_or_deleted(item_id: ItemId, user: CurrentUser, db: deps.DbSession) -> None:
    """The item of the path, also when it was deleted, is in a project of the signed-in user."""
    await item_access(db).check_item_open(item_id, user.id)


TraceabilityReads = Annotated[Traceability, Depends(traceability)]
OpensArtifact = Depends(open_artifact)
OpensItemOrDeleted = Depends(open_item_or_deleted)
