"""The httpOnly cookie that carries the raw token of a session between the browser and the
server. Reading, writing and dropping it happen here only, so another way to carry the token
(a bearer header for a client without cookies) is another class beside this one."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from fastapi import Request, Response

# The name of the cookie.
SESSION_COOKIE = "khoailanggraph_session"


class SessionTokenCookie:
    """Reads the token of a session from a request, and has the browser keep or forget it."""

    def __init__(self, *, secure: bool) -> None:
        self._secure = secure

    @staticmethod
    def token_of(request: Request) -> str | None:
        """The token that the browser sent; None without the cookie."""
        return request.cookies.get(SESSION_COOKIE) or None

    def set_on(self, response: Response, token: str) -> None:
        """Have the browser keep the token, over HTTPS only when `secure`."""
        response.set_cookie(
            key=SESSION_COOKIE,
            value=token,
            httponly=True,
            samesite="lax",
            secure=self._secure,
            path="/",
        )

    @staticmethod
    def drop_from(response: Response) -> None:
        """Have the browser forget the token."""
        response.delete_cookie(key=SESSION_COOKIE, path="/")
