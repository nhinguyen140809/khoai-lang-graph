"""The enum classes that a type annotation names, at any depth."""

from __future__ import annotations

from enum import StrEnum
from typing import NotRequired, TypedDict

from khoailanggraph.shared.types.annotation_classes import enum_classes_in


class Colour(StrEnum):
    RED = "red"


class Size(StrEnum):
    SMALL = "small"


class Inner(TypedDict):
    size: Size | None


class Outer(TypedDict):
    colours: list[Colour]
    inner: NotRequired[Inner]
    name: str


def test_the_enums_of_the_fields_and_of_nested_typed_dicts_are_found() -> None:
    assert enum_classes_in(Outer) == {Colour, Size}


def test_an_annotation_without_an_enum_names_none() -> None:
    assert enum_classes_in(dict[str, list[int]]) == frozenset()
