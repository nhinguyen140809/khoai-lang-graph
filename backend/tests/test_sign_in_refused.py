"""An account that may not sign in gets no session, whatever password it gives."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import pytest
import sqlalchemy as sa

from khoailanggraph.composition.container import container_of
from khoailanggraph.modules.accounts.domain.user import UserStatus
from khoailanggraph.modules.accounts.infrastructure.tables import SessionRow, UserRow
from support.api_helpers import REGISTER

if TYPE_CHECKING:
    from fastapi import FastAPI
    from httpx import AsyncClient

ORIGIN = {"Origin": "http://localhost:3000"}
CREDENTIALS = {"email": REGISTER["email"], "password": REGISTER["password"]}


@pytest.mark.parametrize(
    "closed",
    [
        {"status": UserStatus.DISABLED},
        {"deleted_at": datetime(2026, 1, 1, tzinfo=UTC)},
    ],
    ids=["disabled", "deleted"],
)
async def test_an_account_that_may_not_sign_in_gets_no_session(
    app: FastAPI, client: AsyncClient, closed: dict[str, Any]
) -> None:
    await client.post("/auth/register", json=REGISTER, headers=ORIGIN)
    sessions = container_of(app).session_factory()
    async with sessions() as db:
        await db.execute(sa.update(UserRow).values(**closed))
        await db.commit()

    response = await client.post("/auth/login", json=CREDENTIALS, headers=ORIGIN)

    assert response.status_code == 401
    assert response.json()["detail"] == "The email or the password is wrong."
    assert "set-cookie" not in response.headers
    async with sessions() as db:
        assert await db.scalar(sa.select(sa.func.count()).select_from(SessionRow)) == 0
        assert await db.scalar(sa.select(UserRow.last_login_at)) is None
