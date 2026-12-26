"""The shapes of the definition entries name the keys of the definition schema."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, get_args

import pytest

from khoailanggraph.modules.artifacts.domain.kinds.links import LinkPair, LinkQuotes
from khoailanggraph.modules.artifacts.domain.rules.content_rules import ListedValue
from khoailanggraph.modules.workflow.definition import definition_schema
from khoailanggraph.modules.workflow.domain.question_type import QuestionType
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    definition_entries as entries,
)

if TYPE_CHECKING:
    from collections.abc import Callable

_SCHEMA = definition_schema()
_DEFINED = _SCHEMA["$defs"]

# Each shape, and how to find its object in the schema.
_SHAPES: dict[type, Callable[[], dict[str, Any]]] = {
    entries.AgentRoleDefinition: lambda: _DEFINED["agentRole"],
    entries.StageDefinition: lambda: _DEFINED["stage"],
    entries.CheckpointOption: lambda: _DEFINED["option"],
    entries.QuestionChoice: lambda: _DEFINED["choice"],
    entries.QuestionAnswer: lambda: _DEFINED["answer"],
    entries.CheckpointQuestion: lambda: _DEFINED["question"],
    entries.EdgeDefinition: lambda: _DEFINED["edge"],
    entries.QuestionRules: lambda: _SCHEMA["properties"]["question_rules"],
    entries.ArtifactKindDefinition: lambda: _DEFINED["artifactKind"],
    entries.IssueRule: lambda: _DEFINED["issueRule"],
    entries.ItemKindDefinition: lambda: _DEFINED["itemKind"],
    entries.LinkTypeDefinition: lambda: _DEFINED["linkType"],
    LinkQuotes: lambda: _DEFINED["linkType"]["properties"]["quotes"],
    LinkPair: lambda: _DEFINED["linkPair"],
    entries.ValueListDefinition: lambda: _DEFINED["valueList"],
    ListedValue: lambda: _DEFINED["valueList"]["properties"]["values"]["items"],
    entries.ToolDefinition: lambda: _DEFINED["tool"],
    entries.ToolUseLines: lambda: _DEFINED["tool"]["properties"]["uses"],
    entries.PersonaAspectDefinition: lambda: _DEFINED["personaAspect"],
    entries.ExportTemplateDefinition: lambda: _DEFINED["exportTemplate"],
}


def _node_kinds() -> list[dict[str, Any]]:
    """The schema objects of the kinds of node that a node may be one of."""
    return [_DEFINED[ref["$ref"].rsplit("/", 1)[-1]] for ref in _DEFINED["node"]["oneOf"]]


@pytest.mark.parametrize("shape", list(_SHAPES), ids=lambda shape: shape.__name__)
def test_a_shape_has_the_required_and_optional_keys_of_its_schema_object(shape: Any) -> None:
    schema_object = _SHAPES[shape]()
    required = set(schema_object["required"])

    assert set(shape.__required_keys__) == required
    assert set(shape.__optional_keys__) == set(schema_object["properties"]) - required


def test_a_node_requires_the_keys_of_every_kind_of_node_and_allows_the_keys_of_any() -> None:
    kinds = _node_kinds()
    required = set.intersection(*(set(kind["required"]) for kind in kinds))
    allowed = set().union(*(kind["properties"] for kind in kinds))
    shape = entries.NodeDefinition

    assert set(shape.__required_keys__) == required
    assert set(shape.__optional_keys__) == allowed - required


def test_the_node_kinds_and_question_types_are_the_ones_of_the_schema() -> None:
    kinds = _node_kinds()
    schema_kinds = {
        value
        for kind in kinds
        for value in kind["properties"]["kind"].get(
            "enum", [kind["properties"]["kind"].get("const")]
        )
    }

    assert set(get_args(entries.NodeKind.__value__)) == schema_kinds
    assert {question_type.value for question_type in QuestionType} == set(
        _DEFINED["question"]["properties"]["type"]["enum"]
    )
