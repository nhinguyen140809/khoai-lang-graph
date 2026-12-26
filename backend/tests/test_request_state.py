"""What a request carries from its middlewares to its routes is read back with its type."""

from __future__ import annotations

from uuid import uuid4

from fastapi import Request

from khoailanggraph.platform.http.request_state import (
    SignedInUser,
    request_id_of,
    set_request_id,
    set_signed_in,
    signed_in_user_of,
    user_id_of,
)
from khoailanggraph.shared.types.aggregate_ids import UserId


def _request() -> Request:
    return Request({"type": "http", "headers": []})


def test_a_request_before_its_middlewares_has_no_id_and_no_user() -> None:
    request = _request()
    assert request_id_of(request) is None
    assert signed_in_user_of(request) is None
    assert user_id_of(request) is None


def test_the_id_and_the_user_given_to_a_request_are_read_back() -> None:
    request = _request()
    user = SignedInUser(id=UserId(uuid4()), session_id=uuid4())
    set_request_id(request, "req-1")
    set_signed_in(request, user)
    assert request_id_of(request) == "req-1"
    assert signed_in_user_of(request) == user
    assert user_id_of(request) == user.id


def test_a_request_signed_out_has_no_user() -> None:
    request = _request()
    set_signed_in(request, SignedInUser(id=UserId(uuid4()), session_id=uuid4()))
    set_signed_in(request, None)
    assert signed_in_user_of(request) is None
    assert user_id_of(request) is None
