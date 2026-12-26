"""The routes that open and close a session: register, login and logout. They are open to a visitor
without a session."""

from __future__ import annotations

from http import HTTPStatus

from fastapi import APIRouter, Request, Response

from khoailanggraph.modules.accounts.application.password_sign_in import PasswordCredentials
from khoailanggraph.modules.accounts.application.user_sessions import SessionClient
from khoailanggraph.modules.accounts.infrastructure.auth import rate_limits as auth_rate_limits
from khoailanggraph.modules.accounts.infrastructure.auth.schemas import (
    LoginBody,  # noqa: TC001 - FastAPI reads the annotation at run time
    RegisterBody,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.accounts.infrastructure.dependencies import (
    PasswordMethod,  # noqa: TC001 - FastAPI reads the annotation at run time
    SessionCookie,  # noqa: TC001 - FastAPI reads the annotation at run time
    UserRegistration,  # noqa: TC001 - FastAPI reads the annotation at run time
    UserSignIn,  # noqa: TC001 - FastAPI reads the annotation at run time
)
from khoailanggraph.modules.accounts.infrastructure.profile.schemas import (
    ProfileResponse,
    profile_response,
)
from khoailanggraph.shared.http.responses.guard_errors import raises
from khoailanggraph.shared.types.errors import ErrorCode

router = APIRouter(tags=["auth"])


def _session_client_of(request: Request) -> SessionClient:
    """The browser and the address that a new session is listed with."""
    return SessionClient(
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )


@router.post(
    "/auth/register",
    status_code=HTTPStatus.CREATED,
    dependencies=[auth_rate_limits.AuthAttempt],
)
async def register(body: RegisterBody, registration: UserRegistration) -> ProfileResponse:
    """201 with the created user (register does not open a session)."""
    user = await registration.register(body.email, body.password, body.display_name)
    return profile_response(user, monthly_budget_usd=None)  # a new account sets no budget


@router.post(
    "/auth/login", status_code=HTTPStatus.NO_CONTENT, dependencies=[auth_rate_limits.AuthAttempt]
)
@raises(ErrorCode.UNAUTHENTICATED)
async def login(
    request: Request,
    response: Response,
    body: LoginBody,
    sign_in: UserSignIn,
    password: PasswordMethod,
    cookie: SessionCookie,
) -> None:
    """204 with the session cookie; nothing else to read."""
    await auth_rate_limits.count_login(request, body.email)
    token = await sign_in.sign_in(
        password,
        PasswordCredentials(email=body.email, password=body.password),
        _session_client_of(request),
    )
    cookie.set_on(response, token)


@router.post("/auth/logout", status_code=HTTPStatus.NO_CONTENT)
async def logout(
    request: Request, response: Response, sign_in: UserSignIn, cookie: SessionCookie
) -> None:
    """204: revoke the current session and drop the cookie."""
    token = cookie.token_of(request)
    if token is not None:
        await sign_in.sign_out(token)
    cookie.drop_from(response)
