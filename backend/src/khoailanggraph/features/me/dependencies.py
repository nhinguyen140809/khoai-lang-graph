"""What the account routes take from their request."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated

from fastapi import Depends

from khoailanggraph.features.me.current_user import SESSION_COOKIE
from khoailanggraph.features.me.sign_in import PasswordSignIn
from khoailanggraph.platform.http import deps  # noqa: TC001 - FastAPI reads the annotation at run time

if TYPE_CHECKING:
    from fastapi import Response


class SessionCookie:
    """The httpOnly cookie that holds the raw token of a session in the browser."""

    def __init__(self, *, secure: bool) -> None:
        self._secure = secure

    def set_on(self, response: Response, token: str) -> None:
        """Have the browser keep the token."""
        response.set_cookie(
            key=SESSION_COOKIE,
            value=token,
            httponly=True,
            samesite="lax",
            secure=self._secure,
            path="/",
        )


def session_cookie(settings: deps.CurrentSettings) -> SessionCookie:
    """The cookie, sent over HTTPS only when the settings say so."""
    return SessionCookie(secure=settings.auth.session_cookie_secure)


def password_sign_in(db: deps.DbSession, settings: deps.CurrentSettings) -> PasswordSignIn:
    """The sign-in by the auth settings."""
    return PasswordSignIn(db, settings.auth)


def default_monthly_budget(settings: deps.CurrentSettings) -> float | None:
    """The budget (US dollars) of a user who has none of their own."""
    return settings.runs.default_monthly_budget_usd


Cookie = Annotated[SessionCookie, Depends(session_cookie)]
SignIn = Annotated[PasswordSignIn, Depends(password_sign_in)]
DefaultMonthlyBudget = Annotated[float | None, Depends(default_monthly_budget)]
