"""The definition file is valid against its schema and the rules a JSON Schema
cannot express (docs/workflow/README.md §4)."""

from __future__ import annotations

import json
from importlib import resources
from typing import TYPE_CHECKING, Any

import pytest
from jsonschema import Draft202012Validator

from khoailanggraph.modules.artifacts.domain.content import registry
from khoailanggraph.modules.artifacts.domain.rules.entry_rules import PerProject
from khoailanggraph.modules.workflow import CheckpointPurpose, NodeId, checkpoint_purpose
from khoailanggraph.modules.workflow.definition import catalogs
from khoailanggraph.modules.workflow.domain.role_execution import ExecutionMode
from khoailanggraph.modules.workflow.domain.role_material import OverflowKind
from khoailanggraph.modules.workflow.requirements_graph.context import agent_roles
from khoailanggraph.modules.workflow.requirements_graph.context.context_recipes import recipe_of
from khoailanggraph.modules.workflow.requirements_graph.definition import (
    workflow_definition as wf,
)
from khoailanggraph.shared.kernel.run_defaults import RunDefaults
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind
from support.workflow_document import DOCUMENT

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        NodeDefinition,
    )


@pytest.fixture
def definition_schema() -> dict[str, Any]:
    return catalogs.definition_schema()


def test_the_schema_and_the_rules_know_the_same_numbers_of_artifacts(
    definition_schema: dict[str, Any],
) -> None:
    per_project = definition_schema["$defs"]["artifactKind"]["properties"]["per_project"]
    assert per_project["enum"] == list(PerProject)


def test_the_schema_and_the_workflow_know_the_same_purposes_of_a_checkpoint(
    definition_schema: dict[str, Any],
) -> None:
    purpose = definition_schema["$defs"]["checkpointNode"]["properties"]["purpose"]
    assert purpose["enum"] == list(CheckpointPurpose)


def test_a_checkpoint_that_states_no_purpose_is_a_review() -> None:
    review: NodeDefinition = {
        "id": NodeId("checkpoint_spec"),
        "kind": "checkpoint",
        "label": "Spec",
    }
    ask: NodeDefinition = {**review, "purpose": "ask"}
    assert checkpoint_purpose(review) is CheckpointPurpose.REVIEW
    assert checkpoint_purpose(ask) is CheckpointPurpose.ASK


def test_the_run_stops_at_an_agent_node_only_for_the_questions_of_its_agent() -> None:
    engineer: NodeDefinition = {
        "id": NodeId("requirement_engineer"),
        "kind": "agent",
        "label": "Engineer",
    }
    assert checkpoint_purpose(engineer) is CheckpointPurpose.ASK


def test_definition_validates_against_its_schema(definition_schema: dict[str, Any]) -> None:
    Draft202012Validator(definition_schema).validate(DOCUMENT)


def test_exactly_one_start_and_one_end() -> None:
    kinds = [node.get("kind") for node in DOCUMENT["nodes"]]
    assert kinds.count("start") == 1
    assert kinds.count("end") == 1


def test_every_named_id_exists() -> None:
    nodes = wf.latest_definition().graph.nodes()
    node_ids = set(nodes)
    stages = set(wf.latest_definition().graph.stages())
    roles = set(wf.latest_definition().roles.agent_roles())
    artifact_kinds = set(wf.latest_definition().documents.artifact_kinds())
    item_kinds = set(wf.latest_definition().documents.item_kinds())

    for edge in wf.latest_definition().graph.edges():
        assert str(edge["source"]) in node_ids | {"__start__"}
        assert str(edge["target"]) in node_ids | {"__end__"}
        if edge.get("option") is not None:
            checkpoint_options = {
                str(option["key"]) for option in nodes[edge["source"]].get("options", [])
            }
            assert str(edge["option"]) in checkpoint_options
    for node in DOCUMENT["nodes"]:
        if node.get("agent_role") is not None:
            assert str(node["agent_role"]) in roles
        if node.get("stage") is not None:
            assert str(node["stage"]) in stages
    for artifact in DOCUMENT["artifact_kinds"]:
        assert str(artifact["kind"]) in artifact_kinds
        for item_kind in artifact.get("item_kinds", []):
            assert str(item_kind) in item_kinds
    for role in wf.latest_definition().roles.agent_roles().values():
        for kind in [*role.get("reads", []), *role.get("writes", [])]:
            assert str(kind) in artifact_kinds, (role["key"], kind)


def test_every_agent_role_that_a_node_names_in_code_is_one_of_the_definition() -> None:
    assert set(wf.latest_definition().roles.role_names()) >= agent_roles.NAMED_IN_CODE


def test_every_agent_role_says_which_kinds_it_reads_and_writes() -> None:
    for role in wf.latest_definition().roles.agent_roles().values():
        assert "reads" in role, role["key"]
        assert "writes" in role, role["key"]


def test_every_agent_role_reads_the_kinds_it_writes() -> None:
    """A step reads what it changes: the keys, the links and the quotes of its own document."""
    for role in wf.latest_definition().roles.agent_roles().values():
        assert set(role["writes"]) <= set(role["reads"]), role["key"]


def test_checkpoint_options_route_and_default_exactly_once() -> None:
    nodes = wf.latest_definition().graph.nodes()
    per_node_targets: dict[str, set[str]] = {node_id: set() for node_id in nodes}
    for edge in wf.latest_definition().graph.edges():
        if "option" in edge:
            per_node_targets.setdefault(str(edge["source"]), set()).add(str(edge["option"]))

    for node_id, node in wf.latest_definition().graph.checkpoint_nodes().items():
        if node.get("purpose") == "ask":
            # A checkpoint that only asks has no option: the run goes on to the next node.
            assert node["options"] == [], node_id
            leaving = [
                edge for edge in wf.latest_definition().graph.edges() if edge["source"] == node_id
            ]
            assert len(leaving) == 1, node_id
            assert leaving[0]["option"] is None, node_id
            continue
        options = {str(option["key"]) for option in node.get("options", [])}
        is_defaults = [option for option in node.get("options", []) if option.get("is_default")]
        assert len(is_defaults) == 1, f"{node_id} needs exactly one default option"
        assert options, f"{node_id} has no options"
        routed = per_node_targets.get(node_id, set())
        assert options == routed, f"{node_id} options {options} != edges {routed}"


def test_every_item_kind_has_a_home() -> None:
    homed = {
        str(kind)
        for artifact in DOCUMENT["artifact_kinds"]
        for kind in artifact.get("item_kinds", [])
    }
    assert homed == set(wf.latest_definition().documents.item_kinds())


def test_value_from_targets_a_per_project_artifact() -> None:
    # Every x-value-from reference found in the content schemas names a
    # `per_project: one` artifact kind and a list-of-strings field of it.
    artifact_kinds = wf.latest_definition().documents.artifact_kinds()
    for kind in registry.all_kinds():
        schema = dict(registry.schema_dict(kind))
        for spec in schema.get("properties", {}).values():
            if not isinstance(spec, dict) or "x-value-from" not in spec:
                continue
            artifact_name, field_name = str(spec["x-value-from"]).split(".", maxsplit=1)
            artifact_kind = ArtifactKind(artifact_name)
            artifact = artifact_kinds.get(artifact_kind)
            assert artifact is not None
            assert artifact.get("per_project") == "one"
            target_schema = dict(registry.schema_dict(artifact_kind))
            target_field = target_schema.get("properties", {}).get(field_name)
            assert isinstance(target_field, dict)
            assert target_field.get("type") == "array"
            assert target_field.get("items", {}).get("type") == "string"


def test_run_parameter_defaults_validate() -> None:
    schema = wf.latest_definition().run_defaults_rules.run_parameters_schema()
    for _name, spec in schema.get("properties", {}).items():  # noqa: PERF102 - older than the rule
        default = spec.get("default")
        if default is None:
            continue
        validator = Draft202012Validator(spec)
        validator.validate(default)


def test_state_schema_is_valid_json_schema() -> None:
    Draft202012Validator.check_schema(wf.latest_definition().graph.state_schema())


def test_every_tool_has_its_words_and_a_mark_the_schema_allows(
    definition_schema: dict[str, Any],
) -> None:
    marks = set(definition_schema["$defs"]["tool"]["properties"]["icon"]["enum"])
    for key, tool in wf.latest_definition().agent_tools.tools().items():
        assert tool["uses"]["one"].strip(), key
        assert "{count}" in tool["uses"]["other"], key
        assert tool["icon"] in marks, key


def test_act_catalog_keys_are_unique_and_described() -> None:
    catalog = json.loads(
        (
            resources.files("khoailanggraph.modules.workflow.definition") / "acts.catalog.json"
        ).read_text(encoding="utf-8")
    )
    keys = [entry["key"] for entry in catalog["acts"]]
    assert len(keys) == len(set(keys))
    for entry in catalog["acts"]:
        assert entry["title"].strip(), entry["key"]
        assert entry["description"].strip(), entry["key"]


def test_every_act_a_stage_or_a_tool_names_is_in_the_catalog() -> None:
    catalog = catalogs.act_catalog()
    named = [
        (f"stage {stage['key']}", act)
        for stage in DOCUMENT["stages"]
        for act in stage.get("acts", [])
    ] + [
        (f"tool {key}", act)
        for key, tool in wf.latest_definition().agent_tools.tools().items()
        for act in tool.get("acts", [])
    ]
    assert named, "the definition names no act"
    for owner, act in named:
        assert act in catalog, f"{owner} names the unknown act {act}"


def test_a_stage_with_acts_is_not_internal() -> None:
    for stage in DOCUMENT["stages"]:
        if stage["internal"]:
            assert not stage.get("acts"), stage["key"]


def test_command_catalog_keys_are_unique_described_and_checked() -> None:
    catalog = json.loads(
        (
            resources.files("khoailanggraph.modules.workflow.definition") / "commands.catalog.json"
        ).read_text(encoding="utf-8")
    )
    keys = [entry["key"] for entry in catalog["commands"]]
    assert keys, "the catalog holds no command"
    assert len(keys) == len(set(keys))
    for entry in catalog["commands"]:
        assert entry["title"].strip(), entry["key"]
        assert entry["description"].strip(), entry["key"]
        assert entry["needs"] in set(catalogs.CommandNeed), entry["key"]


def test_the_matrix_template_says_so_and_an_earlier_version_is_read_by_key() -> None:
    latest = wf.latest_definition().documents
    first = wf.definition_at(1)
    assert first is not None

    assert latest.shows_traceability_matrix("traceability_matrix")
    assert not latest.shows_traceability_matrix("product_backlog")
    assert first.documents.shows_traceability_matrix("traceability_matrix")
    assert not first.documents.shows_traceability_matrix("full_project")


def test_the_roles_that_work_with_tools_are_those_that_the_definition_names() -> None:
    roles = wf.latest_definition().roles
    modes = {role: roles.execution_of(role).mode for role in roles.role_names()}

    assert modes.pop(agent_roles.PLANNER) is ExecutionMode.TOOL_LOOP
    assert modes.pop(agent_roles.INTENT_ROUTER) is ExecutionMode.TOOL_LOOP
    assert modes.pop(agent_roles.ANALYST) is ExecutionMode.TOOL_LOOP
    assert modes.pop(agent_roles.REQUIREMENT_ENGINEER) is ExecutionMode.TOOL_LOOP
    assert modes.pop(agent_roles.BACKLOG_MANAGER) is ExecutionMode.TOOL_LOOP
    assert set(modes.values()) == {ExecutionMode.STRUCTURED_OUTPUT}


def test_every_section_with_a_budget_is_one_that_the_role_reads_once() -> None:
    roles = wf.latest_definition().roles
    for role in roles.role_names():
        names = [budget.section for budget in roles.material_of(role)]
        recipe = recipe_of(role, roles.execution_of(role).mode)
        assert set(names) <= set(recipe.sections), role
        assert len(names) == len(set(names)), role


def test_only_a_role_with_tools_lists_a_section_that_is_too_long() -> None:
    """A list of keys helps only a role that can read the entries by their key."""
    roles = wf.latest_definition().roles
    for role in roles.role_names():
        if roles.execution_of(role).mode is not ExecutionMode.TOOL_LOOP:
            assert OverflowKind.INDEX not in {b.overflow for b in roles.material_of(role)}, role


@pytest.mark.parametrize(
    ("execution", "valid"),
    [
        ({"mode": "structured_output"}, True),
        (
            {
                "mode": "tool_loop",
                "tools": [{"name": "entries_read"}],
                "max_turns_parameter": "max_turns",
                "max_tool_calls_parameter": "max_turns",
            },
            True,
        ),
        ({"mode": "tool_loop"}, False),
        ({"mode": "one_shot"}, False),
    ],
)
def test_a_tool_loop_names_its_tools_and_the_parameters_of_its_limits(
    definition_schema: dict[str, Any], execution: dict[str, Any], *, valid: bool
) -> None:
    defs = definition_schema["$defs"]
    validator = Draft202012Validator({"$defs": defs, "$ref": "#/$defs/roleExecution"})

    assert validator.is_valid(execution) is valid


def test_a_run_stops_for_the_user_at_the_checkpoints_and_at_the_agents_that_ask() -> None:
    points = wf.latest_definition().pause_points()

    assert points[: len(wf.latest_definition().graph.checkpoint_names())] == list(
        wf.latest_definition().graph.checkpoint_names()
    )
    assert NodeId("requirement_engineer") in points
    assert NodeId("analyst") not in points, "the analyst has no tool that asks"


def test_the_reviews_of_a_run_may_name_an_agent_that_asks_and_no_other_agent() -> None:
    rules = wf.latest_definition().run_defaults_rules
    defaults = RunDefaults(review_checkpoints=["requirement_engineer", "analyst"])

    problems = rules.run_defaults_problems("run_config", defaults)

    assert [problem["field"] for problem in problems] == ["run_config.review_checkpoints.1"]
