"""A dependency declares its errors once, for every method or for some methods."""

from __future__ import annotations

from khoailanggraph.shared.http.responses.guard_errors import UNSAFE_METHODS, errors_of, raises
from khoailanggraph.shared.types.errors import ErrorCode


@raises(ErrorCode.NOT_FOUND)
def _finds() -> None:
    """A dependency that answers 404 for every method."""


@raises(ErrorCode.FORBIDDEN, methods=UNSAFE_METHODS)
def _guards_changes() -> None:
    """A dependency that refuses only a state change."""


def _declares_nothing() -> None:
    """A dependency with no error of its own."""


def test_the_errors_of_a_request_are_those_its_dependencies_declare_for_its_method() -> None:
    calls = [_finds, _guards_changes, _declares_nothing]

    assert errors_of(calls, "GET") == {ErrorCode.NOT_FOUND}
    assert errors_of(calls, "POST") == {ErrorCode.NOT_FOUND, ErrorCode.FORBIDDEN}


def test_a_declaration_returns_the_dependency_itself() -> None:
    assert _finds() is None
    assert errors_of([object()], "GET") == set()
