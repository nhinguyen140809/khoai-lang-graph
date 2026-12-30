"""The tools that a definition gives every role running as a tool loop."""

from __future__ import annotations

import json
from typing import Any

from jsonschema import Draft202012Validator

from khoailanggraph.modules.workflow.definition.catalogs import definition_schema
from khoailanggraph.modules.workflow.domain.role_execution import ExecutionMode, RoleTool
from khoailanggraph.modules.workflow.requirements_graph.definition.definition_sections import (
    AgentRoles,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.workflow_definition import (
    definition_bytes,
)
from khoailanggraph.modules.workflow.requirements_graph.tools.entry_search_tool import (
    ENTRIES_SEARCH,
)
from khoailanggraph.shared.kernel.agent_role import AgentRole

SHARED = "entries_overview"


def _latest_with_shared_tool() -> dict[str, Any]:
    document: dict[str, Any] = json.loads(definition_bytes())
    document["tools_of_every_loop_role"] = [{"name": SHARED}]
    return document


def _roles_by_mode(document: dict[str, Any], mode: ExecutionMode) -> list[dict[str, Any]]:
    return [
        role
        for role in document["agent_roles"]
        if role.get("execution", {}).get("mode", ExecutionMode.STRUCTURED_OUTPUT) == mode
    ]


def test_the_schema_takes_the_tools_of_every_loop_role() -> None:
    errors = list(Draft202012Validator(definition_schema()).iter_errors(_latest_with_shared_tool()))

    assert errors == []


def test_a_loop_role_reads_the_shared_tools_first_and_each_tool_once() -> None:
    document = _latest_with_shared_tool()
    roles = AgentRoles(document)

    for role in _roles_by_mode(document, ExecutionMode.TOOL_LOOP):
        own = [RoleTool(tool["name"]) for tool in role["execution"]["tools"]]
        tools = roles.execution_of(AgentRole(role["key"])).tools

        assert tools[0] == RoleTool(SHARED)
        assert tools[1:] == tuple(tool for tool in own if tool.name != SHARED)


def test_a_role_that_answers_once_gets_no_shared_tool() -> None:
    document = _latest_with_shared_tool()
    roles = AgentRoles(document)
    structured = _roles_by_mode(document, ExecutionMode.STRUCTURED_OUTPUT)

    assert structured
    assert all(roles.execution_of(AgentRole(role["key"])).tools == () for role in structured)


def test_without_shared_tools_a_loop_role_keeps_its_own_tools() -> None:
    document: dict[str, Any] = json.loads(definition_bytes())
    del document["tools_of_every_loop_role"]
    roles = AgentRoles(document)

    for role in _roles_by_mode(document, ExecutionMode.TOOL_LOOP):
        own = tuple(RoleTool(tool["name"]) for tool in role["execution"]["tools"])

        assert roles.execution_of(AgentRole(role["key"])).tools == own


def test_every_loop_role_of_the_latest_definition_searches_the_items() -> None:
    document: dict[str, Any] = json.loads(definition_bytes())
    roles = AgentRoles(document)
    loop_roles = _roles_by_mode(document, ExecutionMode.TOOL_LOOP)

    assert loop_roles
    assert all(
        RoleTool(ENTRIES_SEARCH) in roles.execution_of(AgentRole(role["key"])).tools
        for role in loop_roles
    )
