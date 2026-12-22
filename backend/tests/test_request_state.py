"""What a request carries from its middlewares to its routes is read back with its type."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import uuid4

import pytest
from fastapi import Request

from khoailanggraph.platform.http.request_state import (
    request_id_of,
    session_id_of,
    set_request_id,
    set_signed_in,
    user_id_of,
    user_of,
)


@dataclass(frozen=True)
class _User:
    name: str


@dataclass(frozen=True)
class _OtherUser:
    name: str


def _request() -> Request:
    return Request({"type": "http", "headers": []})


def test_a_request_before_its_middlewares_has_no_id_user_or_session() -> None:
    request = _request()
    assert request_id_of(request) is None
    assert user_of(request, _User) is None
    assert session_id_of(request) is None


def test_the_id_and_the_user_given_to_a_request_are_read_back() -> None:
    request = _request()
    user, session_id = _User("an"), uuid4()
    set_request_id(request, "req-1")
    set_signed_in(request, user, session_id)
    assert request_id_of(request) == "req-1"
    assert user_of(request, _User) is user
    assert session_id_of(request) == session_id


def test_a_request_signed_out_has_no_user_and_no_session() -> None:
    request = _request()
    set_signed_in(request, _User("an"), uuid4())
    set_signed_in(request, None)
    assert user_of(request, _User) is None
    assert session_id_of(request) is None


def test_a_user_of_another_kind_is_refused() -> None:
    request = _request()
    set_signed_in(request, _OtherUser("an"))
    with pytest.raises(TypeError, match="_User"):
        user_of(request, _User)


def test_the_id_of_the_signed_in_user_is_read_without_its_kind() -> None:
    request = _request()
    user_id = uuid4()

    set_signed_in(request, _User("an"), uuid4(), user_id)
    signed_in = user_id_of(request)
    set_signed_in(request, None)

    assert (signed_in, user_id_of(request)) == (user_id, None)
