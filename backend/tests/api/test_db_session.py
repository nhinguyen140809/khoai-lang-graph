"""The session of a request: what it wrote is committed before the client hears of it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import patch

from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from khoailanggraph.api.versions import V1_PREFIX
from support.api_helpers import REGISTER

if TYPE_CHECKING:
    from fastapi import FastAPI


async def test_a_write_is_committed_before_the_response_is_sent(app: FastAPI) -> None:
    order: list[str] = []
    commit = AsyncSession.commit

    async def noting_commit(session: AsyncSession) -> None:
        await commit(session)
        order.append("commit")

    async def noting_app(scope: Any, receive: Any, send: Any) -> None:
        async def noting_send(message: Any) -> None:
            if message["type"] == "http.response.start":
                order.append("response")
            await send(message)

        await app(scope, receive, noting_send)

    async with (
        app.router.lifespan_context(app),
        AsyncClient(
            transport=ASGITransport(app=noting_app),
            base_url=f"http://test{V1_PREFIX}",
            headers={"Origin": "http://localhost:3000"},
        ) as http,
    ):
        with patch.object(AsyncSession, "commit", noting_commit):
            response = await http.post("/auth/register", json=REGISTER)

    assert response.status_code == 201, response.text
    assert order[-1] == "response"
    assert "commit" in order
