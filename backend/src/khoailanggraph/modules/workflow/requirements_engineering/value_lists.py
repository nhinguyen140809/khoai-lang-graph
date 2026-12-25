"""The values of the value lists of the definition, as types of the fields of the output models."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BeforeValidator

from khoailanggraph.modules.workflow.requirements_engineering.definition import latest_definition
from khoailanggraph.shared.types.vocabulary import Vocabulary


def _enum(name: str, fallback: tuple[str, ...]) -> object:
    """A Literal of the value list of the current definition version.

    The provider enforces the enum at generation time, so a value outside the
    list cannot reach the store. A value that differs in its form only, such as
    `Must`, is read as the one of the list.
    """
    entries = latest_definition().documents.value_lists().get(name, [])
    values = tuple(str(entry["key"]) for entry in entries) or fallback
    vocabulary = Vocabulary(values)

    def spelled_as_listed(value: object) -> object:
        return (vocabulary.same_as(value) or value) if isinstance(value, str) else value

    return Annotated[Literal[values], BeforeValidator(spelled_as_listed)]


# The value list of the priorities of a requirement.
PRIORITY_VALUE_LIST = "priority"
Priority = _enum(PRIORITY_VALUE_LIST, ("must", "should", "could", "wont"))
AmbiguityType = _enum("ambiguity_type", ("lexical", "syntactic", "semantic", "vague", "incomplete"))
ConflictType = _enum(
    "conflict_type", ("between_requirements", "between_stakeholders", "with_constraint")
)
