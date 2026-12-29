"""The counters of the item keys in the database: a number is given once, and the numbers of work
that is never saved are given back, so that the same work done again gets the same keys."""

from __future__ import annotations

from typing import TYPE_CHECKING
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.orm import Session

from khoailanggraph.modules.artifacts.infrastructure.stores.entry_store import SqlKeyNumbers
from khoailanggraph.shared.database.db import Base
from khoailanggraph.shared.kernel.aggregate_ids import ProjectId

if TYPE_CHECKING:
    from collections.abc import Iterator

PROJECT = ProjectId(uuid4())
COUNTER = "RAW"


@pytest.fixture
def session() -> Iterator[Session]:
    engine = sa.create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as opened:
        yield opened


def test_numbers_given_back_are_given_again(session: Session) -> None:
    numbers = SqlKeyNumbers(session)
    first = [numbers.next_number(PROJECT, COUNTER) for _ in range(2)]

    numbers.give_back()

    assert [numbers.next_number(PROJECT, COUNTER) for _ in range(2)] == first == [1, 2]


def test_numbers_that_another_work_took_since_are_kept(session: Session) -> None:
    mine, other = SqlKeyNumbers(session), SqlKeyNumbers(session)
    mine.next_number(PROJECT, COUNTER)
    other.next_number(PROJECT, COUNTER)

    mine.give_back()

    assert SqlKeyNumbers(session).next_number(PROJECT, COUNTER) == 3
