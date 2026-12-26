"""The routes of the password and the sessions of the signed-in user."""

from __future__ import annotations

from http import HTTPStatus
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Response

from khoailanggraph.modules.accounts.infrastructure.dependencies import (
    SessionCookie,  # noqa: TC001 - FastAPI reads the annotation at run time
    SignedInSessions,  # noqa: TC001 - FastAPI reads the annotation at run time
    UserPasswordChange,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.accounts.infrastructure.security.schemas import (
    ChangePasswordBody,
    SessionResponse,
    session_response,
)
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.http.responses.pages import Page
from khoailanggraph.shared.http.session.current_user import CurrentUser  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["account"])


@router.post("/me/password", status_code=HTTPStatus.NO_CONTENT)
async def change_password(
    body: ChangePasswordBody, user: CurrentUser, password_change: UserPasswordChange
) -> Response:
    """Change the password; the session of the request stays and every other one is revoked."""
    await password_change.change_password(
        user.id, user.session_id, body.current_password, body.new_password
    )
    return Response(status_code=HTTPStatus.NO_CONTENT)


@router.get("/me/sessions")
async def list_sessions(user: CurrentUser, sessions: SignedInSessions) -> Page[SessionResponse]:
    """The sessions of the user that are not revoked and not expired."""
    live = await sessions.live_sessions(user.id)
    return Page(items=[session_response(one, user.session_id) for one in live], next_cursor=None)


@router.delete("/me/sessions/{session_id}", status_code=HTTPStatus.NO_CONTENT)
@raises(ErrorCode.NOT_FOUND)
async def revoke_session(
    session_id: UUID, user: CurrentUser, sessions: SignedInSessions, cookie: SessionCookie
) -> Response:
    """Revoke one session; revoking the current one signs the user out."""
    await sessions.revoke_session(user.id, session_id)
    response = Response(status_code=HTTPStatus.NO_CONTENT)
    if session_id == user.session_id:
        cookie.drop_from(response)
    return response
