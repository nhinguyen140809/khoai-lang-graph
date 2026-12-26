"""What a request carries from its middlewares to its routes, written and read with its type.

The state of a request is untyped, so every other module writes and reads its parts here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from uuid import UUID

    from fastapi import Request

    from khoailanggraph.shared.types.aggregate_ids import UserId


def set_request_id(request: Request, request_id: str) -> None:
    """Keep the id given to the request."""
    request.state.request_id = request_id


def request_id_of(request: Request) -> str | None:
    """The id given to the request; None before it was given one."""
    value = getattr(request.state, "request_id", None)
    return value if isinstance(value, str) else None


@dataclass(frozen=True, slots=True)
class SignedInUser:
    """Who sent a request: the id of the user and the id of the session they signed in with."""

    id: UserId
    session_id: UUID


def set_signed_in(request: Request, user: SignedInUser | None) -> None:
    """Keep the signed-in user of the request, or no user."""
    request.state.signed_in_user = user


def signed_in_user_of(request: Request) -> SignedInUser | None:
    """The signed-in user of the request; None without one."""
    value = getattr(request.state, "signed_in_user", None)
    return value if isinstance(value, SignedInUser) else None


def user_id_of(request: Request) -> UserId | None:
    """The id of the signed-in user of the request; None without one."""
    user = signed_in_user_of(request)
    return None if user is None else user.id
