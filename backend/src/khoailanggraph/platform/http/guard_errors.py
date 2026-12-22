"""The errors that a dependency or a route can answer with, declared where it raises them.

A guard is declared once and used by many routes, so the errors of a route in the schema of the API
are gathered from the guards it depends on: a new route lists the errors of its guards without
saying them again.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from khoailanggraph.shared.types.errors import ErrorCode

# The safe methods of HTTP: they only read, so a guard of state changes lets them through.
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})
# The unsafe methods of HTTP: the routes that change state.
UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


@dataclass(frozen=True)
class DeclaredErrors:
    """The errors of one callable, and the methods it answers them for; None means every method."""

    codes: tuple[ErrorCode, ...]
    methods: frozenset[str] | None = None


# Keyed by the function itself, the object that `Depends` and a route hold.
_DECLARED: dict[object, DeclaredErrors] = {}


def raises[F](*codes: ErrorCode, methods: Iterable[str] | None = None) -> Callable[[F], F]:
    """Declare the errors that a dependency or a route answers with, for the methods given or for
    every method."""
    declared = DeclaredErrors(codes, None if methods is None else frozenset(methods))

    def declare(call: F) -> F:
        _DECLARED[call] = declared
        return call

    return declare


def errors_of(calls: Iterable[object], method: str) -> set[ErrorCode]:
    """The errors that these callables declare for a request of this method."""
    found: set[ErrorCode] = set()
    for call in calls:
        declared = _DECLARED.get(call)
        if declared is not None and (declared.methods is None or method in declared.methods):
            found.update(declared.codes)
    return found
