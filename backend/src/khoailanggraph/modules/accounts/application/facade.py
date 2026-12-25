"""What other modules may read of the accounts. Every operation delegates to the repositories;
the one rule it adds is that a deleted account counts as no user."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.domain.user_settings import DEFAULT_LANGUAGE
from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.accounts.domain.repositories import (
        ModelSettingReadRepository,
        SyncUserRepository,
        UserReadRepository,
        UserSettingsReadRepository,
    )
    from khoailanggraph.modules.accounts.domain.user import User
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.aggregate_ids import UserId
    from khoailanggraph.shared.types.language import Language
    from khoailanggraph.shared.types.model_id import ModelId


class AccountsFacade:
    """The public API of the accounts: reads about a user that other modules need. A user who
    deleted the account counts as no user. Reading never writes: a user who never saved settings
    gets the defaults, which the facade does not store."""

    def __init__(
        self,
        users: UserReadRepository,
        settings: UserSettingsReadRepository,
        model_settings: ModelSettingReadRepository,
    ) -> None:
        self._users = users
        self._settings = settings
        self._model_settings = model_settings

    async def has_user(self, user_id: UserId) -> bool:
        """Whether a user with this id exists and has not deleted the account."""
        return await self._user(user_id) is not None

    async def monthly_budget_usd(self, user_id: UserId) -> float | None:
        """The monthly budget that the user set; None when they set none."""
        user = await self._user(user_id)
        return None if user is None else user.monthly_budget_usd

    async def default_output_language(self, user_id: UserId) -> Language:
        """The language that the documents of a new project of the user are written in."""
        settings = await self._settings.of_user(user_id)
        return DEFAULT_LANGUAGE if settings is None else settings.default_output_language

    async def run_defaults(self, user_id: UserId) -> RunDefaults:
        """The settings of a new run that the user set; every field None when they set none."""
        settings = await self._settings.of_user(user_id)
        return RunDefaults() if settings is None else settings.run_defaults

    async def chosen_models(self, user_id: UserId) -> Mapping[AgentRole, ModelId]:
        """The model that the user chose for each agent role; a role missing has none chosen."""
        return {
            setting.agent_role: setting.model_id
            for setting in await self._model_settings.of_user(user_id)
        }

    async def _user(self, user_id: UserId) -> User | None:
        user = await self._users.by_id(user_id)
        return None if user is None or user.is_deleted() else user


class SyncAccountsFacade:
    """The public API of the accounts for a run that walks its steps without awaiting."""

    def __init__(self, users: SyncUserRepository) -> None:
        self._users = users

    def monthly_budget_usd(self, user_id: UserId) -> float | None:
        """The monthly budget that the user set; None when they set none. The budget of a user who
        deleted the account still holds, so that a run they started keeps its limit."""
        user = self._users.by_id(user_id)
        return None if user is None else user.monthly_budget_usd
