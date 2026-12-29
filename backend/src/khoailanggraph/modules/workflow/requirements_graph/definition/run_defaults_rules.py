"""Where a run may stop for the user, and the rules that the run defaults of a user or a project
hold, as one version of the workflow definition says them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from jsonschema import Draft202012Validator

from khoailanggraph.modules.workflow.requirements_graph.definition import messages
from khoailanggraph.shared.kernel.agent_role import AgentRole

if TYPE_CHECKING:
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_sections import (
        AgentRoles,
        DefinitionGraph,
        Document,
    )
    from khoailanggraph.shared.kernel.node_id import NodeId
    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.types.errors import FieldProblem
    from khoailanggraph.shared.types.open_types import JsonSchema

_DEFAULT = "default"


def pause_points(graph: DefinitionGraph, roles: AgentRoles) -> list[NodeId]:
    """The nodes at which a run may stop for the user, which `review_checkpoints` chooses from:
    the checkpoints, in the order of the file, then the agents whose role asks the user inside its
    loop."""
    asking = [
        node
        for node, spec in graph.agent_nodes().items()
        if roles.execution_of(AgentRole(spec["agent_role"])).asks_user
    ]
    return [*graph.checkpoint_names(), *asking]


class RunDefaultsRules:
    """The parameters of a run, and the rules that the run defaults of a user or a project hold."""

    def __init__(self, document: Document, graph: DefinitionGraph, roles: AgentRoles) -> None:
        self._document = document
        self._graph = graph
        self._roles = roles

    def run_parameters_schema(self) -> JsonSchema:
        """The JSON Schema of the run config `parameters`."""
        return dict(self._document["run_parameters_schema"])

    def run_parameter_defaults(self) -> dict[str, object]:
        """The default of each run parameter that has one."""
        properties = self.run_parameters_schema()["properties"]
        return {name: spec["default"] for name, spec in properties.items() if _DEFAULT in spec}

    def run_defaults_problems(self, prefix: str, defaults: RunDefaults) -> list[FieldProblem]:
        """The problems of run defaults, as `{field, message}` at the path of the field under
        `prefix`: the reviews are checkpoints, the limits are in range, and each parameter is one
        of this version and fits its schema."""
        problems = self._review_problems(prefix, defaults.review_checkpoints)
        if defaults.max_steps is not None and defaults.max_steps < 1:
            problems.append({"field": f"{prefix}.max_steps", "message": messages.AT_LEAST_ONE})
        if defaults.max_cost_usd is not None and defaults.max_cost_usd < 0:
            problems.append({"field": f"{prefix}.max_cost_usd", "message": messages.NOT_NEGATIVE})
        return problems + self._parameter_problems(prefix, defaults.parameters)

    def _review_problems(self, prefix: str, reviews: list[str] | None) -> list[FieldProblem]:
        problems: list[FieldProblem] = []
        checkpoints = set(pause_points(self._graph, self._roles))
        seen: set[str] = set()
        for index, checkpoint in enumerate(reviews or []):
            field = f"{prefix}.review_checkpoints.{index}"
            if checkpoint not in checkpoints:
                problems.append({"field": field, "message": messages.NOT_A_CHECKPOINT})
            elif checkpoint in seen:
                problems.append({"field": field, "message": messages.GIVEN_TWICE})
            seen.add(checkpoint)
        return problems

    def _parameter_problems(
        self, prefix: str, parameters: dict[str, object] | None
    ) -> list[FieldProblem]:
        problems: list[FieldProblem] = []
        properties = self.run_parameters_schema()["properties"]
        for name, value in (parameters or {}).items():
            field = f"{prefix}.parameters.{name}"
            if name not in properties:
                problems.append({"field": field, "message": messages.NOT_A_PARAMETER})
                continue
            error = next(Draft202012Validator(properties[name]).iter_errors(value), None)
            if error is not None:
                problems.append({"field": field, "message": error.message})
        return problems
