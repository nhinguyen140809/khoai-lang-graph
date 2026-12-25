"""The sections of one version of the workflow definition, each keyed for its callers: the graph,
the catalog of what the documents hold, the agent roles, the tools of the agents and the rules of
run defaults. `WorkflowDefinition` holds one of each.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from jsonschema import Draft202012Validator

from khoailanggraph.domain.entry_rules import DefinitionRules
from khoailanggraph.modules.workflow.domain.checkpoint_purpose import CheckpointPurpose
from khoailanggraph.modules.workflow.requirements_engineering import messages
from khoailanggraph.modules.workflow.shared import definition_schema
from khoailanggraph.shared.types.workflow_kinds import ArtifactKind, ItemKind, LinkType

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.workflow.application.ports import RoleModelProblems
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.errors import FieldProblem
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.run_defaults import RunDefaults

# A definition file, and its entries, as plain JSON.
type Document = Mapping[str, Any]
type Entry = dict[str, Any]
type Entries = dict[str, Entry]

_CHECKPOINT = "checkpoint"
_AGENT = "agent"
_DEFAULT = "default"
_PURPOSE = "purpose"
# The purpose of a checkpoint that does not state one, as the schema of every definition sets it.
_DEFAULT_PURPOSE = CheckpointPurpose(
    definition_schema()["$defs"]["checkpointNode"]["properties"][_PURPOSE][_DEFAULT]
)
# The export templates whose file is the traceability matrix; a published definition does not
# say it of its templates.
_MATRIX_TEMPLATE_KEYS = frozenset({"traceability_matrix"})


def checkpoint_purpose(node: Mapping[str, object]) -> CheckpointPurpose:
    """What the user does at a checkpoint node; a node that states no purpose is a review."""
    return CheckpointPurpose(str(node.get(_PURPOSE, _DEFAULT_PURPOSE)))


def _keyed(document: Document, name: str) -> Entries:
    """A list of `{key: ...}` entries of the definition, keyed by that key."""
    return {str(entry["key"]): entry for entry in document.get(name, [])}


class DefinitionGraph:
    """The graph: its stages, nodes and edges, the questions its checkpoints put, and the state
    that a run carries through it."""

    def __init__(self, document: Document) -> None:
        self._document = document

    def stages(self) -> Entries:
        """The stages, keyed by stage, in the order of the file."""
        return _keyed(self._document, "stages")

    def acts_by_stage(self) -> dict[str, list[str]]:
        """The keys of the acts that each stage names, for the stages that name any."""
        return {
            key: list(stage["acts"]) for key, stage in self.stages().items() if stage.get("acts")
        }

    def nodes(self) -> Entries:
        """The nodes, keyed by node id."""
        return {str(entry["id"]): entry for entry in self._document["nodes"]}

    def edges(self) -> list[Entry]:
        """The edges, in the order of the file."""
        return list(self._document["edges"])

    def checkpoint_nodes(self) -> Entries:
        """Only the checkpoint nodes, keyed by node id."""
        return {key: node for key, node in self.nodes().items() if node.get("kind") == _CHECKPOINT}

    def checkpoint_names(self) -> list[str]:
        """The ids of the checkpoint nodes, in the order of the file; a run pauses at these by
        default."""
        return list(self.checkpoint_nodes())

    def agent_nodes(self) -> Entries:
        """Only the agent nodes, keyed by node id."""
        return {key: node for key, node in self.nodes().items() if node.get("kind") == _AGENT}

    def checkpoint_options(self, node_id: str) -> list[Entry]:
        """The options of a checkpoint node (empty for other nodes)."""
        return list(self.nodes().get(node_id, {}).get("options", []))

    def question_rules(self) -> dict[str, int]:
        """The limits of the questions that an agent puts to the user: `max_questions` at one
        checkpoint, and `min_choices` to `max_choices` choices for a selection."""
        return {key: int(value) for key, value in self._document["question_rules"].items()}

    def question_brief_key(self, ask_node: str) -> str:
        """The review brief where the questions of an `ask` checkpoint wait: the brief of the
        review that it comes before (`asks_before`), or its own when no review follows it."""
        return str(self.nodes()[ask_node].get("asks_before") or ask_node)

    def state_schema(self) -> Entry:
        """The JSON Schema of the state that a run of the graph carries from step to step."""
        return dict(self._document["state_schema"])


class DocumentCatalog:
    """What the documents of the workflow may hold: the kinds of artifacts, items and links, the
    value lists their contents take, the aspects a persona is scored on, and the export
    templates."""

    def __init__(self, document: Document) -> None:
        self._document = document

    def value_lists(self) -> dict[str, list[Entry]]:
        """Every named value list: name -> its value entries."""
        return {
            str(entry["key"]): list(entry.get("values", []))
            for entry in self._document["value_lists"]
        }

    def artifact_kinds(self) -> dict[ArtifactKind, Entry]:
        """The artifact kinds, keyed by kind, in the order of the file."""
        return {
            ArtifactKind(str(entry["kind"])): entry for entry in self._document["artifact_kinds"]
        }

    def item_kinds(self) -> dict[ItemKind, Entry]:
        """The item kinds, keyed by kind."""
        return {ItemKind(str(entry["kind"])): entry for entry in self._document["item_kinds"]}

    def link_types(self) -> dict[LinkType, Entry]:
        """The link types, keyed by link type."""
        return {LinkType(key): entry for key, entry in _keyed(self._document, "link_types").items()}

    def persona_aspects(self) -> list[Entry]:
        """The aspects that every persona is scored on, defined by the system (the first tier)."""
        return [dict(entry) for entry in self._document.get("persona_aspects", [])]

    def export_templates(self) -> Entries:
        """The export templates, keyed by template."""
        return _keyed(self._document, "export_templates")

    def shows_traceability_matrix(self, template_key: str) -> bool:  # noqa: PLR6301 - a question of the catalog
        """Whether the file of the export template is the traceability matrix."""
        return template_key in _MATRIX_TEMPLATE_KEYS

    def rules(self) -> DefinitionRules:
        """What the rules of a change need to know of this version."""
        return DefinitionRules(
            artifact_kinds=self.artifact_kinds(),
            link_types=self.link_types(),
            value_lists=self.value_lists(),
        )


class AgentRoles:
    """The agent roles, and the models that may be chosen for each."""

    def __init__(self, document: Document) -> None:
        self._document = document

    def agent_roles(self) -> Entries:
        """The agent roles, keyed by role."""
        return _keyed(self._document, "agent_roles")

    def role_names(self) -> list[str]:
        """The names of the agent roles, in the order of the file."""
        return list(self.agent_roles())

    def model_problems(
        self,
        prefix: str,
        choices: Mapping[AgentRole, ModelId],
        role_model_problems: RoleModelProblems,
    ) -> list[FieldProblem]:
        """The problems of a map of agent role to model: the role is one of this version and the
        model is in the registry and allowed for the role."""
        return [
            {"field": f"{prefix}.{role}", "message": message}
            for role, model in choices.items()
            for message in self.role_choice_problems(role, model, role_model_problems)
        ]

    def role_choice_problems(
        self, role: AgentRole, model: ModelId, role_model_problems: RoleModelProblems
    ) -> list[str]:
        """Why the model may not be chosen for the agent role: the role is not one of this version,
        or `role_model_problems` finds a problem with the model. Empty when it may."""
        if role not in self.agent_roles():
            return [messages.NOT_A_ROLE]
        return role_model_problems(role, model)


class AgentTools:
    """The tools that the agents call, and the acts that each names."""

    def __init__(self, document: Document) -> None:
        self._document = document

    def tools(self) -> Entries:
        """The tools, keyed by tool. A definition may have none."""
        return {str(entry["key"]): entry for entry in self._document.get("tools", [])}

    def acts_by_tool(self) -> dict[str, list[str]]:
        """The keys of the acts that each tool names."""
        return {key: list(tool.get("acts", [])) for key, tool in self.tools().items()}


class RunDefaultsRules:
    """The parameters of a run, and the rules that the run defaults of a user or a project hold."""

    def __init__(self, document: Document, graph: DefinitionGraph) -> None:
        self._document = document
        self._graph = graph

    def run_parameters_schema(self) -> Entry:
        """The JSON Schema of the run config `parameters`."""
        return dict(self._document["run_parameters_schema"])

    def run_parameter_defaults(self) -> Entry:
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
        checkpoints = set(self._graph.checkpoint_names())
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
