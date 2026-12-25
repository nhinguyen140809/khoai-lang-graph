"""A column of a `StrEnum` stores the value as text and reads back the member."""

from __future__ import annotations

from enum import StrEnum

import pytest
from sqlalchemy.dialects import sqlite

from khoailanggraph.shared.database.db import StrEnumType

DIALECT = sqlite.dialect()


class Light(StrEnum):
    RED = "red"
    GREEN = "green"


def test_a_member_is_stored_as_its_value_and_read_back_as_the_member() -> None:
    column = StrEnumType(Light)

    stored = column.process_bind_param(Light.RED, DIALECT)
    read = column.process_result_value(stored, DIALECT)

    assert stored == "red"
    assert type(stored) is str
    assert read is Light.RED


def test_a_value_outside_the_enum_is_refused_before_it_is_stored() -> None:
    with pytest.raises(ValueError, match="'blue' is not a valid Light"):
        StrEnumType(Light).process_bind_param("blue", DIALECT)


def test_null_stays_null() -> None:
    column = StrEnumType(Light)

    assert column.process_bind_param(None, DIALECT) is None
    assert column.process_result_value(None, DIALECT) is None
