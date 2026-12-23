"""What the accounts read and write their records through. The application calls these; the
infrastructure implements them over the tables of the module, inside the transaction of the
caller."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from collections.abc import Sequence
    from datetime import datetime, timedelta
    from uuid import UUID

    from khoailanggraph.modules.accounts.domain.user import User
    from khoailanggraph.modules.accounts.domain.user_session import UserSession
    from khoailanggraph.modules.accounts.domain.user_settings import ModelSetting, UserSettings


class UserRepository(Protocol):
    """The users."""

    async def by_id(self, user_id: UUID) -> User | None:
        """The user of an id, deleted or not; None when there is none."""
        ...

    async def by_email(self, email: str) -> User | None:
        """The user of a normalized email address; None when there is none."""
        ...

    async def add(self, user: User) -> None:
        """Keep a new user."""
        ...

    async def save(self, user: User) -> None:
        """Write the fields of a user that was read from here."""
        ...


class SyncUserRepository(Protocol):
    """The users, for a caller that does not await."""

    def by_id(self, user_id: UUID) -> User | None:
        """The user with this id, deleted or not; None when there is none."""
        ...


class UserSessionRepository(Protocol):
    """The sessions of the users."""

    async def by_id(self, session_id: UUID) -> UserSession | None:
        """The session of an id, live or not; None when there is none."""
        ...

    async def live_by_token_hash(self, token_hash: str, now: datetime) -> UserSession | None:
        """The live session of a token hash at `now`; None when there is none."""
        ...

    async def live_of_user(self, user_id: UUID, now: datetime) -> Sequence[UserSession]:
        """The live sessions of a user at `now`, the most recently seen first."""
        ...

    async def add(self, user_session: UserSession) -> None:
        """Keep a new session."""
        ...

    async def save(self, user_session: UserSession) -> None:
        """Write the fields of a session that was read from here."""
        ...

    async def touch(self, session_id: UUID, now: datetime, interval: timedelta) -> None:
        """Write `now` as the last use of a session whose last use is older than `interval`
        before it; a session used more recently is not written."""
        ...

    async def revoke_by_token_hash(self, token_hash: str, now: datetime) -> bool:
        """Revoke the unrevoked session of a token hash; True when there was one."""
        ...

    async def revoke_others(self, user_id: UUID, kept_id: UUID | None, now: datetime) -> None:
        """Revoke every unrevoked session of a user but `kept_id`."""
        ...


class UserSettingsRepository(Protocol):
    """The settings of the users."""

    async def of_user(self, user_id: UUID) -> UserSettings | None:
        """The settings of a user; None for a user who has none yet."""
        ...

    async def add(self, settings: UserSettings) -> None:
        """Keep the first settings of a user."""
        ...

    async def save(self, settings: UserSettings) -> None:
        """Write the settings of a user that were read from here."""
        ...


class ModelSettingRepository(Protocol):
    """The model each user chose for each agent role."""

    async def of_user(self, user_id: UUID) -> Sequence[ModelSetting]:
        """The model settings of a user, by agent role."""
        ...

    async def replace(self, user_id: UUID, model_settings: Sequence[ModelSetting]) -> None:
        """Replace every model setting of a user with these."""
        ...
