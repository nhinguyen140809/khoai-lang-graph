"""A user and their settings change only through their methods, which leave the time of the last
change alone when nothing changes and refuse any change of a deleted user."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest

from khoailanggraph.modules.accounts.domain.user import User, UserRole, UserStatus
from khoailanggraph.modules.accounts.domain.user_settings import Theme, default_settings
from khoailanggraph.shared.types.aggregate_ids import UserId
from khoailanggraph.shared.types.errors import AppError, ErrorCode

CREATED_AT = datetime(2026, 1, 1, tzinfo=UTC)
LATER = CREATED_AT + timedelta(days=1)


def _user(*, deleted_at: datetime | None = None) -> User:
    return User(
        id=UserId(uuid4()),
        email="linh@example.com",
        password_hash="hash",
        display_name="Linh",
        avatar_url=None,
        role=UserRole.USER,
        status=UserStatus.ACTIVE,
        email_verified_at=None,
        last_login_at=None,
        monthly_budget_usd=None,
        created_at=CREATED_AT,
        updated_at=CREATED_AT,
        deleted_at=deleted_at,
    )


def test_a_new_display_name_is_trimmed_and_moves_the_time_of_the_last_change() -> None:
    user = _user()

    changed = user.change_display_name("  Linh Pham ", LATER)

    assert (changed, user.display_name, user.updated_at) == (True, "Linh Pham", LATER)


def test_the_same_display_name_and_avatar_change_nothing() -> None:
    user = _user()

    changed = [user.change_display_name(" Linh ", LATER), user.change_avatar(None, LATER)]

    assert (changed, user.updated_at) == ([False, False], CREATED_AT)


def test_a_sign_in_keeps_its_time_without_changing_the_account() -> None:
    user = _user()

    user.record_sign_in(LATER)

    assert (user.last_login_at, user.updated_at) == (LATER, CREATED_AT)


@pytest.mark.parametrize(
    "change",
    [
        lambda user: user.change_display_name("Other", LATER),
        lambda user: user.change_avatar("https://example.com/a.png", LATER),
        lambda user: user.change_password_hash("other-hash", LATER),
        lambda user: user.record_sign_in(LATER),
    ],
)
def test_a_deleted_user_takes_no_change(change: object) -> None:
    user = _user(deleted_at=CREATED_AT)

    with pytest.raises(AppError) as raised:
        change(user)  # type: ignore[operator]

    assert raised.value.code == ErrorCode.NOT_FOUND


def test_settings_move_the_time_of_the_last_change_only_when_one_differs() -> None:
    settings = default_settings(UserId(uuid4()), CREATED_AT)

    unchanged = settings.change({"theme": Theme.SYSTEM}, LATER)
    changed = settings.change({"theme": Theme.DARK, "notify_on_interrupt": True}, LATER)

    assert (unchanged, changed, settings.theme, settings.updated_at) == (
        False,
        True,
        Theme.DARK,
        LATER,
    )
