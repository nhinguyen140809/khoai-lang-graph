"""A page of a list, and where the next one starts."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from khoailanggraph.shared.database.paging import fetch_page, page_of

if TYPE_CHECKING:
    from collections.abc import AsyncIterator


class _Base(DeclarativeBase):
    pass


class NumberRow(_Base):
    __tablename__ = "numbers"

    id: Mapped[int] = mapped_column(primary_key=True)


# (cursor, limit, the numbers of the page, the next cursor) over the list 1, 2, 3, 4.
PAGES = [
    pytest.param(0, 3, [1, 2, 3], 3, id="more entries follow"),
    pytest.param(3, 3, [4], None, id="the last page is not full"),
    pytest.param(2, 2, [3, 4], None, id="the last page is exactly full"),
    pytest.param(0, 4, [1, 2, 3, 4], None, id="the whole list fits"),
    pytest.param(9, 2, [], None, id="a position after the end"),
]


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as connection:
        await connection.run_sync(_Base.metadata.create_all)
    async with AsyncSession(engine) as opened:
        opened.add_all(NumberRow(id=number) for number in (1, 2, 3, 4))
        await opened.flush()
        yield opened
    await engine.dispose()


@pytest.mark.parametrize(("cursor", "limit", "numbers", "following"), PAGES)
def test_a_page_of_a_list(
    cursor: int, limit: int, numbers: list[int], following: int | None
) -> None:
    assert page_of([1, 2, 3, 4], cursor=cursor, limit=limit) == (numbers, following)


@pytest.mark.parametrize(("cursor", "limit", "numbers", "following"), PAGES)
async def test_a_page_of_a_query(
    session: AsyncSession, cursor: int, limit: int, numbers: list[int], following: int | None
) -> None:
    statement = select(NumberRow).order_by(NumberRow.id)

    rows, next_cursor = await fetch_page(session, statement, cursor=cursor, limit=limit)

    assert ([row.id for row in rows], next_cursor) == (numbers, following)
