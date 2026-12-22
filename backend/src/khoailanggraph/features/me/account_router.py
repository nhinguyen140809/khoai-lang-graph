"""The account routes beyond the profile: password, sessions, model settings and usage."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID  # noqa: TC003 - FastAPI reads the annotation at run time

from fastapi import APIRouter, Query, Request, Response

from khoailanggraph.features import model_catalog  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.features.me import account
from khoailanggraph.features.me import account_schemas as schemas
from khoailanggraph.features.me.current_user import SESSION_COOKIE, CurrentUser
from khoailanggraph.features.me.dependencies import (
    DefaultMonthlyBudget,  # noqa: TC001 - FastAPI reads the annotation at run time
    SignIn,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time
from khoailanggraph.platform.http.guard_errors import raises
from khoailanggraph.platform.http.pages import Page
from khoailanggraph.platform.http.request_state import session_id_of
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["account"])


@router.post("/me/password", status_code=204)
async def change_password(
    body: schemas.PasswordBody,
    request: Request,
    user: CurrentUser,
    sign_in: SignIn,
) -> Response:
    """Change the password; the session of the request stays and every other one is revoked."""
    current = session_id_of(request)
    await sign_in.change_password(user, current, body)
    return Response(status_code=204)


@router.get("/me/sessions")
async def list_sessions(
    request: Request, user: CurrentUser, db: deps.DbSession
) -> Page[schemas.SessionView]:
    """The sessions of the user that are not revoked and not expired."""
    current = session_id_of(request)
    return Page(items=await account.list_sessions(db, user, current), next_cursor=None)


@router.delete("/me/sessions/{session_id}", status_code=204)
@raises(ErrorCode.NOT_FOUND)
async def revoke_session(
    session_id: UUID,
    request: Request,
    user: CurrentUser,
    db: deps.DbSession,
) -> Response:
    """Revoke one session; revoking the current one signs the user out."""
    await account.revoke_session(db, user, session_id)
    response = Response(status_code=204)
    if session_id == session_id_of(request):
        response.delete_cookie(key=SESSION_COOKIE, path="/")
    return response


@router.get("/me/model-settings")
async def get_model_settings(user: CurrentUser, db: deps.DbSession) -> Page[schemas.ModelSetting]:
    """The model the user chose for each agent role."""
    return Page(items=await account.model_settings(db, user), next_cursor=None)


@router.put("/me/model-settings")
async def put_model_settings(
    body: schemas.ModelSettingsBody,
    user: CurrentUser,
    db: deps.DbSession,
    models: model_catalog.ServedModels,
) -> Page[schemas.ModelSetting]:
    """Replace the model settings of the user."""
    return Page(
        items=await account.replace_model_settings(db, user, body, models), next_cursor=None
    )


@router.get("/me/usage")
@raises(ErrorCode.INVALID_REQUEST)
async def get_usage(
    user: CurrentUser,
    db: deps.DbSession,
    default_budget: DefaultMonthlyBudget,
    month: Annotated[str | None, Query()] = None,
    group_by: Annotated[str | None, Query()] = None,
) -> schemas.UsageView:
    """The tokens and the cost of the user in a calendar month, in total and by group."""
    return await account.usage_of_month(db, user, month, group_by, default_budget)
