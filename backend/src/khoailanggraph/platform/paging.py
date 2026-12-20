"""Pages of a list by position: the entries of one page, and where the next page starts."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Sequence

    from sqlalchemy import Select
    from sqlalchemy.ext.asyncio import AsyncSession


def page_of[T](entries: Sequence[T], *, cursor: int, limit: int) -> tuple[list[T], int | None]:
    """The page of a list that is already whole in memory, and the position of the next page; None
    after the last one."""
    end = cursor + limit
    return list(entries[cursor:end]), end if end < len(entries) else None


async def fetch_page[T](
    session: AsyncSession, statement: Select[T], *, cursor: int, limit: int
) -> tuple[list[T], int | None]:
    """One page of the rows of a query, and the position of the next page; None after the last one.
    It reads one row more than the page holds, which tells whether a next page exists. The query
    orders its rows by something unique, or two pages can hold the same row."""
    rows = list((await session.scalars(statement.offset(cursor).limit(limit + 1))).all())
    return rows[:limit], cursor + limit if len(rows) > limit else None
