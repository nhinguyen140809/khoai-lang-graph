"""What other modules read of the accounts: the saved values, or the defaults without writing."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING
from uuid import uuid4

from khoailanggraph.modules.accounts import AccountsFacade
from khoailanggraph.modules.accounts.domain.user import User, UserRole, UserStatus
from khoailanggraph.modules.accounts.domain.user_settings import ModelSetting
from khoailanggraph.shared.types.agent_role import AgentRole
from khoailanggraph.shared.types.language import Language
from khoailanggraph.shared.types.run_defaults import RunDefaults

if TYPE_CHECKING:
    from collections.abc import Sequence
    from uuid import UUID

    from khoailanggraph.modules.accounts.domain.user_settings import UserSettings

PLANNER = AgentRole("planner")


class _NoUsers:
    async def by_id(self, user_id: UUID) -> User | None:
        return None


class _NoSettings:
    async def of_user(self, user_id: UUID) -> UserSettings | None:
        return None


class _ChosenModels:
    async def of_user(self, user_id: UUID) -> Sequence[ModelSetting]:
        return [ModelSetting(agent_role=PLANNER, model_id="model-a")]


class _DeletedUser:
    async def by_id(self, user_id: UUID) -> User | None:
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
            monthly_budget_usd=5.0,
            created_at=now,
            updated_at=now,
            deleted_at=now,
        )


def _facade() -> AccountsFacade:
    return AccountsFacade(_NoUsers(), _NoSettings(), _ChosenModels())  # type: ignore[arg-type]


async def test_a_user_without_settings_reads_the_defaults() -> None:
    facade, user_id = _facade(), uuid4()
    assert await facade.default_output_language(user_id) == Language.EN
    assert await facade.run_defaults(user_id) == RunDefaults()


async def test_an_unknown_user_has_no_budget_and_does_not_exist() -> None:
    facade, user_id = _facade(), uuid4()
    assert not await facade.has_user(user_id)
    assert await facade.monthly_budget_usd(user_id) is None


async def test_a_deleted_user_counts_as_no_user() -> None:
    facade = AccountsFacade(_DeletedUser(), _NoSettings(), _ChosenModels())  # type: ignore[arg-type]
    user_id = uuid4()
    assert not await facade.has_user(user_id)
    assert await facade.monthly_budget_usd(user_id) is None


async def test_the_chosen_models_are_keyed_by_agent_role() -> None:
    assert await _facade().chosen_models(uuid4()) == {PLANNER: "model-a"}
