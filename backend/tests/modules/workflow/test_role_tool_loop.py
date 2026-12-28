"""What every role that works with tools shares: whether the definition runs it that way, the
limits of its loop, and the list of items by title that it reads instead of the items."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles as roles
from khoailanggraph.modules.workflow.requirements_graph.context.prompt_views import title_chunks
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    latest_definition,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.role_tool_loop import (
    LoopLimitMissingError,
    loop_limits,
    works_with_tools,
)


def test_the_definition_says_which_role_works_with_tools() -> None:
    definition = latest_definition()

    assert works_with_tools(definition, roles.ANALYST)
    assert not works_with_tools(definition, roles.PERSONA_AGENT)


def test_a_role_that_names_no_parameter_for_a_limit_is_refused() -> None:
    execution = latest_definition().roles.execution_of(roles.ANALYST)
    parameters: Any = object()

    with pytest.raises(LoopLimitMissingError):
        loop_limits(replace(execution, max_turns_parameter=None), parameters)


def test_the_items_are_listed_by_key_with_their_kind_and_title() -> None:
    items: list[Any] = [
        {"key": "REQ-002", "kind": "analyzed_requirement", "content": {"title": "Export"}},
        {"key": "REQ-001", "kind": "analyzed_requirement", "content": {"title": "Login"}},
    ]

    chunks = title_chunks(items)

    assert [chunk.text for chunk in chunks] == [
        "REQ-001 analyzed_requirement: Login",
        "REQ-002 analyzed_requirement: Export",
    ]
