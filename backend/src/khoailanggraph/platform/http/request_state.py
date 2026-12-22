"""What a request carries from its middlewares to its routes, written and read with its type.

The state of a request is untyped, so every other module writes and reads its parts here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import UUID

if TYPE_CHECKING:
    from fastapi import Request


def set_request_id(request: Request, request_id: str) -> None:
    """Keep the id given to the request."""
    request.state.request_id = request_id


def request_id_of(request: Request) -> str | None:
    """The id given to the request; None before it was given one."""
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


def set_signed_in(
    request: Request,
    user: object | None,
    session_id: UUID | None = None,
    user_id: UUID | None = None,
) -> None:
    """Keep the user of the session of the request, the id of that session and the id of the user,
    or no user."""
    request.state.user = user
    request.state.session_id = session_id
    request.state.user_id = user_id


def user_of[T](request: Request, kind: type[T]) -> T | None:
    """The signed-in user of the request, checked to be of its kind; None without one."""
    user = getattr(request.state, "user", None)
    if user is None:
        return None
    if not isinstance(user, kind):
        msg = f"the user of a request is not a {kind.__name__}"
        raise TypeError(msg)
    return user


def session_id_of(request: Request) -> UUID | None:
    """The id of the session that the request was signed in with; None without one."""
    value = getattr(request.state, "session_id", None)
    return value if isinstance(value, UUID) else None


def user_id_of(request: Request) -> UUID | None:
    """The id of the signed-in user of the request, for code that does not know the kind of a
    user; None without one."""
    value = getattr(request.state, "user_id", None)
    return value if isinstance(value, UUID) else None
