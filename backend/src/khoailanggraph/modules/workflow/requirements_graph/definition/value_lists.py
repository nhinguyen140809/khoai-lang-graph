"""The values of the value lists of the definition, as types of the fields of the output models."""

from __future__ import annotations

from typing import TYPE_CHECKING, Annotated, Literal

from pydantic import BeforeValidator

from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.shared.texts.vocabulary import Vocabulary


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


# The value list of the kinds of a source document, and the kind of a document that fits no other.
SOURCE_TYPE_VALUE_LIST = "source_type"
OTHER_SOURCE_TYPE = ListedKey("other")
# What an interview message does, for the messages that a node writes itself.
OPENING_MESSAGE = ListedKey("opening")
FOLLOW_UP_MESSAGE = ListedKey("follow_up")
ANSWER_MESSAGE = ListedKey("answer")

# The value list of the priorities of a requirement.
PRIORITY_VALUE_LIST = "priority"
if TYPE_CHECKING:
    # The type checker reads a key of the list; the output model reads the values of the list
    # that the definition holds, which are known only at run time.
    Priority = ListedKey
    AmbiguityType = ListedKey
    ConflictType = ListedKey
else:
    Priority = _enum(PRIORITY_VALUE_LIST, ("must", "should", "could", "wont"))
    AmbiguityType = _enum(
        "ambiguity_type", ("lexical", "syntactic", "semantic", "vague", "incomplete")
    )
    ConflictType = _enum(
        "conflict_type", ("between_requirements", "between_stakeholders", "with_constraint")
    )
