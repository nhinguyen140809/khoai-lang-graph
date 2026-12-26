"""The facade of the accounts over the database session of the caller, so its reads join the
transaction of the caller."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.application.facade import AccountsFacade
from khoailanggraph.modules.accounts.infrastructure.repositories.user_settings import (
    SqlModelSettingRepository,
    SqlUserSettingsRepository,
)
from khoailanggraph.modules.accounts.infrastructure.repositories.users import SqlUserRepository

if TYPE_CHECKING:
    from khoailanggraph.shared.database.session_types import AsyncSession


def accounts_facade(db: AsyncSession) -> AccountsFacade:
    """The facade of the accounts that reads with the session `db`."""
    return AccountsFacade(
        SqlUserRepository(db), SqlUserSettingsRepository(db), SqlModelSettingRepository(db)
    )
