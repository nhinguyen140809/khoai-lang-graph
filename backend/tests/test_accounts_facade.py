"""What other modules read of the accounts: the saved values, or the defaults without writing."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from khoailanggraph.modules.accounts import AccountsFacade
from khoailanggraph.modules.accounts.domain.repositories import (
    ModelSettingReadRepository,
    UserReadRepository,
    UserSettingsReadRepository,
)
from khoailanggraph.modules.accounts.domain.user import User, UserRole, UserStatus
from khoailanggraph.modules.accounts.domain.user_settings import ModelSetting
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.aggregate_ids import UserId
from khoailanggraph.shared.types.language import Language
from khoailanggraph.shared.types.model_id import ModelId
from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from collections.abc import Sequence

    from khoailanggraph.modules.accounts.domain.user_settings import UserSettings

PLANNER = AgentRole("planner")


class FakeEmptyUserRepository(UserReadRepository):
    async def by_id(self, user_id: UserId) -> User | None:
        return None

    async def by_email(self, email: str) -> User | None:
        return None


class FakeEmptyUserSettingsRepository(UserSettingsReadRepository):
    async def of_user(self, user_id: UserId) -> UserSettings | None:
        return None


class FakeChosenModelSettingRepository(ModelSettingReadRepository):
    async def of_user(self, user_id: UserId) -> Sequence[ModelSetting]:
        return [ModelSetting(agent_role=PLANNER, model_id=ModelId("model-a"))]


class FakeDeletedUserRepository(UserReadRepository):
    async def by_email(self, email: str) -> User | None:
        return None

    async def by_id(self, user_id: UserId) -> User | None:
        now = datetime.now(UTC)
        return User(
            id=user_id,
            email="deleted@example.com",
            password_hash=None,
            display_name="Deleted",
            avatar_url=None,
            role=UserRole.USER,
            status=UserStatus.ACTIVE,
            email_verified_at=None,
            last_login_at=None,
            created_at=now,
            updated_at=now,
            deleted_at=now,
        )


def _facade() -> AccountsFacade:
    return AccountsFacade(
        FakeEmptyUserRepository(),
        FakeEmptyUserSettingsRepository(),
        FakeChosenModelSettingRepository(),
    )


async def test_a_user_without_settings_reads_the_defaults() -> None:
    facade, user_id = _facade(), UserId(uuid4())
    assert await facade.default_output_language(user_id) == Language.EN
    assert await facade.run_defaults(user_id) == RunDefaults()


async def test_an_unknown_user_does_not_exist() -> None:
    facade, user_id = _facade(), UserId(uuid4())
    assert not await facade.has_user(user_id)


async def test_a_deleted_user_counts_as_no_user() -> None:
    facade = AccountsFacade(
        FakeDeletedUserRepository(),
        FakeEmptyUserSettingsRepository(),
        FakeChosenModelSettingRepository(),
    )
    user_id = UserId(uuid4())
    assert not await facade.has_user(user_id)


async def test_the_chosen_models_are_keyed_by_agent_role() -> None:
    assert await _facade().chosen_models(UserId(uuid4())) == {PLANNER: "model-a"}
