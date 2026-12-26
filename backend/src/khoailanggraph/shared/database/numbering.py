"""Giving a new row the next number of its list, whatever other transactions write meanwhile.

Two transactions may both read the last number and both write the next one. A unique index of the
database refuses the second row, which is then written again with the number after it.

The code that writes through an asynchronous session calls it with `AsyncSession.run_sync`.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy.exc import IntegrityError

from khoailanggraph.shared.types.errors import NotNumberedError

if TYPE_CHECKING:
    from collections.abc import Callable

    from sqlalchemy import Select
    from sqlalchemy.orm import Session


# How many times a row is written again when another row took its number.
NUMBER_ATTEMPTS = 8


def next_number(session: Session, last_number: Select[int | None]) -> int:
    """The number after the last one: from 1, without gaps."""
    return (session.scalar(last_number) or 0) + 1


def insert_numbered[RowT](
    session: Session,
    last_number: Select[int | None],
    build: Callable[[int], RowT],
    *,
    what: str,
    on_refused: Callable[[RowT], None] | None = None,
) -> RowT:
    """Write the row that `build` makes for the next number, and return it.

    `last_number` selects the highest number in use. `build` is called again for each attempt.
    `on_refused` gets each row that the database refused, and raises when the number was not the
    reason. `what` names the row in the error of a row that got no number.
    """
    for _attempt in range(NUMBER_ATTEMPTS):
        row = build(next_number(session, last_number))
        try:
            with session.begin_nested():
                session.add(row)
        except IntegrityError:
            if on_refused is not None:
                on_refused(row)
            continue
        return row
    raise NotNumberedError(what)
