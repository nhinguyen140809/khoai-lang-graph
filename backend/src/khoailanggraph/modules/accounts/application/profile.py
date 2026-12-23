"""The profile of a user: what they show of themselves."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.shared.types.errors import unauthenticated

if TYPE_CHECKING:
    from uuid import UUID

    from khoailanggraph.modules.accounts.domain.repositories import UserRepository
    from khoailanggraph.modules.accounts.domain.user import User
    from khoailanggraph.shared.types.clock import Clock


class Profiles:
    """What a user shows of themselves."""

    def __init__(self, users: UserRepository, *, clock: Clock) -> None:
        self._users = users
        self._clock = clock

    async def profile(self, user_id: UUID) -> User:
        """The account of a signed-in user; 401 when it no longer may sign in."""
        user = await self._users.by_id(user_id)
        if user is None or not user.may_sign_in():
            raise unauthenticated()
        return user

    async def update_profile(
        self, user_id: UUID, *, display_name: str | None, avatar_url: str | None
    ) -> User:
        """Change the display name and the avatar that are given; the others keep their
        values."""
        user = await self.profile(user_id)
        if display_name is not None:
            user.display_name = display_name
        if avatar_url is not None:
            user.avatar_url = avatar_url
        user.updated_at = self._clock()
        await self._users.save(user)
        return user
