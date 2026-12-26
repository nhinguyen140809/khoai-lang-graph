"""The request and response shapes of the password and the sessions of the signed-in user."""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict

from khoailanggraph.shared.http.responses.serialization import IsoDatetime

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.accounts.domain.user_session import UserSession


class ChangePasswordBody(BaseModel):
    """The current password, and the one to replace it."""

    model_config = ConfigDict(extra="forbid")

    current_password: str
    new_password: str


class SessionResponse(BaseModel):
    """A live session of the user; `current` marks the one of the request."""

    model_config = ConfigDict(extra="forbid")

    id: str
    expires_at: IsoDatetime
    last_seen_at: IsoDatetime
    user_agent: str | None
    ip_address: str | None
    created_at: IsoDatetime
    current: bool


def session_response(user_session: UserSession, current_id: UUID | None) -> SessionResponse:
    """A session, marked when it is the one of the request."""
    return SessionResponse(
        id=str(user_session.id),
        expires_at=user_session.expires_at,
        last_seen_at=user_session.last_seen_at,
        user_agent=user_session.user_agent,
        ip_address=user_session.ip_address,
        created_at=user_session.created_at,
        current=user_session.id == current_id,
    )
