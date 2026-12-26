"""A session of a user: what a signed-in browser holds the token of."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain import messages
from khoailanggraph.shared.types.errors import not_found

if TYPE_CHECKING:
    from datetime import datetime
    from uuid import UUID

    from khoailanggraph.shared.types.aggregate_ids import UserId


@dataclass(slots=True, kw_only=True)
class UserSession:
    """One sign-in of a user. The raw token is never kept, only its hash."""

    id: UUID
    user_id: UserId
    token_hash: str
    expires_at: datetime
    last_seen_at: datetime
    user_agent: str | None
    ip_address: str | None
    created_at: datetime
    revoked_at: datetime | None

    def is_live(self, now: datetime) -> bool:
        """Whether the session is neither revoked nor expired at `now`."""
        return self.revoked_at is None and self.expires_at > now

    def revoke(self, now: datetime) -> None:
        """End the session at `now`; a session that is revoked or expired already reads like a
        missing one."""
        if not self.is_live(now):
            raise not_found(messages.SESSION_NOT_FOUND)
        self.revoked_at = now
