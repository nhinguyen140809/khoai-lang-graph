"""The enum classes that a type annotation names, at any depth: in its arguments, and in the fields
of a typed dict that it names. A serializer that rebuilds only the classes it is told of reads them
from the type of what it stores."""

from __future__ import annotations

import typing
from enum import Enum
from typing import is_typeddict


def enum_classes_in(annotation: object) -> frozenset[type[Enum]]:
    """The enum classes that `annotation` names, itself included when it is one."""
    found: set[type[Enum]] = set()
    _collect(annotation, found, set())
    return frozenset(found)


def _collect(annotation: object, found: set[type[Enum]], seen: set[int]) -> None:
    if id(annotation) in seen:
        return
    seen.add(id(annotation))
    if isinstance(annotation, type) and issubclass(annotation, Enum):
        found.add(annotation)
        return
    if is_typeddict(annotation):
        for field in typing.get_type_hints(annotation).values():
            _collect(field, found, seen)
        return
    for argument in typing.get_args(annotation):
        _collect(argument, found, seen)
