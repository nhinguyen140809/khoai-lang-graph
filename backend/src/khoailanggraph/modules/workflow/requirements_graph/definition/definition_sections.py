"""The sections of one version of the workflow definition, each keyed for its callers: the graph,
the catalog of what the documents hold, the agent roles, the tools of the agents and the rules of
run defaults. `WorkflowDefinition` holds one of each.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from jsonschema import Draft202012Validator

from khoailanggraph.modules.artifacts.domain.content.registry import schema_dict
from khoailanggraph.modules.artifacts.domain.content.schema_keys import VALUE_LIST_KEY, VALUES_KEY
from khoailanggraph.modules.artifacts.domain.rules.entry_rules import DefinitionRules
from khoailanggraph.modules.workflow.definition import definition_schema
from khoailanggraph.modules.workflow.definition.role_conversations import (
    role_conversation_of,
    summary_rules_of,
)
from khoailanggraph.modules.workflow.domain.checkpoint_purpose import CheckpointPurpose
from khoailanggraph.modules.workflow.domain.role_execution import (
    ExecutionMode,
    RoleExecution,
    RoleTool,
)
from khoailanggraph.modules.workflow.domain.role_material import OverflowKind, SectionBudget
from khoailanggraph.modules.workflow.domain.role_memory import (
    AgentNoteLimits,
    RecapScope,
    RoleMemory,
)
from khoailanggraph.modules.workflow.requirements_graph.definition import messages
from khoailanggraph.shared.kernel.agent_role import AgentRole
from khoailanggraph.shared.kernel.node_id import NodeId
from khoailanggraph.shared.kernel.stage_name import StageName
from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, EntryKind, ItemKind, LinkType
from khoailanggraph.shared.types.open_types import JsonSchema, LibraryValue

if TYPE_CHECKING:
    from collections.abc import Mapping

    from khoailanggraph.modules.artifacts.domain.rules.content_rules import ListedValue
    from khoailanggraph.modules.workflow.application.ports import RoleModelProblems
    from khoailanggraph.modules.workflow.domain.role_conversation import RoleConversation
    from khoailanggraph.modules.workflow.requirements_graph.definition.definition_entries import (
        AgentRoleDefinition,
        ArtifactKindDefinition,
        CheckpointOption,
        EdgeDefinition,
        ExportTemplateDefinition,
        ItemKindDefinition,
        LinkTypeDefinition,
        NodeDefinition,
        PersonaAspectDefinition,
        QuestionRules,
        StageDefinition,
        ToolDefinition,
    )
    from khoailanggraph.shared.kernel.run_defaults import RunDefaults
    from khoailanggraph.shared.types.errors import FieldProblem
    from khoailanggraph.shared.types.model_id import ModelId

# A definition file as plain JSON, checked against the definition schema.
type Document = Mapping[str, LibraryValue]

_CHECKPOINT = "checkpoint"
_AGENT = "agent"
_DEFAULT = "default"
_PURPOSE: Final = "purpose"
# The purpose of a checkpoint that does not state one, as the schema of every definition sets it.
_DEFAULT_PURPOSE = CheckpointPurpose(
    definition_schema()["$defs"]["checkpointNode"]["properties"][_PURPOSE][_DEFAULT]
)
# The export templates whose file is the traceability matrix in a version whose templates do not
# say it.
_MATRIX_TEMPLATE_KEYS = frozenset({"traceability_matrix"})


def checkpoint_purpose(node: NodeDefinition | None) -> CheckpointPurpose:
    """What the user does where the run stops at a node: at an agent node, the agent asks its
    questions; at a checkpoint, what it states, and a review when it states none or the
    definition does not have it."""
    if node is None:
        return _DEFAULT_PURPOSE
    if node.get("kind") == _AGENT:
        return CheckpointPurpose.ASK
    return CheckpointPurpose(node.get(_PURPOSE, _DEFAULT_PURPOSE))


class DefinitionGraph:
    """The graph: its stages, nodes and edges, the questions its checkpoints put, and the state
    that a run carries through it."""

    def __init__(self, document: Document) -> None:
        self._document = document

    def stages(self) -> dict[StageName, StageDefinition]:
        """The stages, keyed by stage, in the order of the file."""
        return {StageName(entry["key"]): entry for entry in self._document.get("stages", [])}

    def acts_by_stage(self) -> dict[StageName, list[str]]:
        """The keys of the acts that each stage names, for the stages that name any."""
        return {
            key: list(stage["acts"]) for key, stage in self.stages().items() if stage.get("acts")
        }

    def nodes(self) -> dict[NodeId, NodeDefinition]:
        """The nodes, keyed by node id."""
        return {NodeId(entry["id"]): entry for entry in self._document["nodes"]}

    def edges(self) -> list[EdgeDefinition]:
        """The edges, in the order of the file."""
        return list(self._document["edges"])

    def checkpoint_nodes(self) -> dict[NodeId, NodeDefinition]:
        """Only the checkpoint nodes, keyed by node id."""
        return {key: node for key, node in self.nodes().items() if node["kind"] == _CHECKPOINT}

    def checkpoint_names(self) -> list[NodeId]:
        """The ids of the checkpoint nodes, in the order of the file; a run pauses at these by
        default."""
        return list(self.checkpoint_nodes())

    def agent_nodes(self) -> dict[NodeId, NodeDefinition]:
        """Only the agent nodes, keyed by node id."""
        return {key: node for key, node in self.nodes().items() if node["kind"] == _AGENT}

    def checkpoint_options(self, node_id: str) -> list[CheckpointOption]:
        """The options of a checkpoint node (empty for other nodes)."""
        node = self.nodes().get(NodeId(node_id))
        return [] if node is None else list(node.get("options", []))

    def question_rules(self) -> QuestionRules:
        """The limits of the questions that an agent puts to the user: `max_questions` at one
        checkpoint, and `min_choices` to `max_choices` choices for a selection."""
        rules: QuestionRules = self._document["question_rules"]
        return rules

    def question_brief_key(self, ask_node: str) -> NodeId:
        """The review brief where the questions of an `ask` checkpoint wait: the brief of the
        review that it comes before (`asks_before`), or its own when no review follows it."""
        return NodeId(self.nodes()[NodeId(ask_node)].get("asks_before") or ask_node)

    def state_schema(self) -> JsonSchema:
        """The JSON Schema of the state that a run of the graph carries from step to step."""
        return dict(self._document["state_schema"])


class DocumentCatalog:
    """What the documents of the workflow may hold: the kinds of artifacts, items and links, the
    value lists their contents take, the aspects a persona is scored on, and the export
    templates."""

    def __init__(self, document: Document) -> None:
        self._document = document

    def value_lists(self) -> dict[str, list[ListedValue]]:
        """Every named value list: name -> its values."""
        return {entry["key"]: list(entry["values"]) for entry in self._document["value_lists"]}

    def field_values(self, field: Mapping[str, object]) -> dict[str, tuple[str, str]]:
        """The fixed values that a field of a content schema may take, each with its title and what
        it means: those of its value list, then those the schema lists itself."""
        listed = self.value_lists().get(str(field.get(VALUE_LIST_KEY, "")), [])
        values = {str(value["key"]): (value["title"], value["description"]) for value in listed}
        own = field.get(VALUES_KEY)
        if isinstance(own, dict):
            values |= {
                str(key): (value["title"], value["description"]) for key, value in own.items()
            }
        return values

    def artifact_kinds(self) -> dict[ArtifactKind, ArtifactKindDefinition]:
        """The artifact kinds, keyed by kind, in the order of the file."""
        return {ArtifactKind(entry["kind"]): entry for entry in self._document["artifact_kinds"]}

    def item_kinds(self) -> dict[ItemKind, ItemKindDefinition]:
        """The item kinds, keyed by kind."""
        return {ItemKind(entry["kind"]): entry for entry in self._document["item_kinds"]}

    def content_schema(self, kind: EntryKind) -> JsonSchema:  # noqa: PLR6301 - a question of the catalog
        """The JSON schema of the content of an artifact kind or an item kind."""
        return schema_dict(kind)

    def link_types(self) -> dict[LinkType, LinkTypeDefinition]:
        """The link types, keyed by link type."""
        return {LinkType(entry["key"]): entry for entry in self._document.get("link_types", [])}

    def persona_aspects(self) -> list[PersonaAspectDefinition]:
        """The aspects that every persona is scored on, defined by the system (the first tier)."""
        aspects: list[PersonaAspectDefinition] = self._document.get("persona_aspects", [])
        return [aspect.copy() for aspect in aspects]

    def export_templates(self) -> dict[str, ExportTemplateDefinition]:
        """The export templates, keyed by template."""
        return {entry["key"]: entry for entry in self._document.get("export_templates", [])}

    def shows_traceability_matrix(self, template_key: str) -> bool:
        """Whether the file of the export template is the traceability matrix: what the template
        says, and for a version whose templates say nothing, the template that has always been."""
        template = self.export_templates().get(template_key)
        fallback = template_key in _MATRIX_TEMPLATE_KEYS
        return fallback if template is None else template.get("shows_traceability_matrix", fallback)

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

    def agent_roles(self) -> dict[AgentRole, AgentRoleDefinition]:
        """The agent roles, keyed by role."""
        return {AgentRole(entry["key"]): entry for entry in self._document.get("agent_roles", [])}

    def execution_of(self, role: AgentRole) -> RoleExecution:
        """How a step of the role runs: one structured output when the definition does not say."""
        entry = self.agent_roles()[role].get("execution")
        if entry is None:
            return RoleExecution(ExecutionMode.STRUCTURED_OUTPUT)
        return RoleExecution(
            mode=ExecutionMode(entry["mode"]),
            tools=tuple(RoleTool(tool["name"]) for tool in entry.get("tools", [])),
            max_turns_parameter=entry.get("max_turns_parameter"),
            max_tool_calls_parameter=entry.get("max_tool_calls_parameter"),
            result_max_tokens=entry.get("result_max_tokens"),
            clear_above_tokens=entry.get("clear_above_tokens"),
        )

    def material_of(self, role: AgentRole) -> tuple[SectionBudget, ...]:
        """The budgets of the sections of the prompt of the role; none when the definition gives
        none, so that no section is shortened."""
        material = self.agent_roles()[role].get("material")
        if material is None:
            return ()
        return tuple(
            SectionBudget(entry["section"], entry["budget_tokens"], OverflowKind(entry["overflow"]))
            for entry in material["sections"]
        )

    def memory_of(self, role: AgentRole) -> RoleMemory:
        """What the role remembers of the earlier steps and leaves for the later ones; its own
        recaps, those of the latest earlier run, and no note, when the definition does not say."""
        entry = self.agent_roles()[role].get("memory")
        if entry is None:
            return RoleMemory()
        default = RoleMemory()
        notes = entry.get("agent_notes")
        return RoleMemory(
            RecapScope(entry.get("recap_scope", default.recap_scope)),
            entry.get("previous_runs", default.previous_runs),
            default.agent_notes
            if notes is None
            else AgentNoteLimits(notes["max_notes"], notes["max_chars"]),
            summary_rules_of(entry.get("recap_summary")),
        )

    def conversation_of(self, role: AgentRole) -> RoleConversation | None:
        """The conversation that the steps of the role take turns in; none for most roles."""
        entry = self.agent_roles()[role].get("conversation")
        if entry is None:
            return None
        return role_conversation_of(entry)

    def recap_roles(self, role: AgentRole) -> list[AgentRole]:
        """The roles whose recaps the role reads in its run, itself first: by its scope, the roles
        that write a kind that it reads, from the reads and writes of the definition. A role
        that holds a conversation leaves no recap, so none is read of it."""
        scope = self.memory_of(role).recap_scope
        roles = self.agent_roles()
        others = [other for other in roles if other != role and self.conversation_of(other) is None]
        own = [] if self.conversation_of(role) is not None else [role]
        if scope is RecapScope.OWN:
            return own
        if scope is RecapScope.RUN:
            return [*own, *others]
        reads = set(roles[role].get("reads", []))
        return [*own, *(other for other in others if reads & set(roles[other].get("writes", [])))]

    def role_names(self) -> list[AgentRole]:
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

    def tools(self) -> dict[str, ToolDefinition]:
        """The tools, keyed by tool. A definition may have none."""
        return {entry["key"]: entry for entry in self._document.get("tools", [])}

    def acts_by_tool(self) -> dict[str, list[str]]:
        """The keys of the acts that each tool names."""
        return {key: list(tool.get("acts", [])) for key, tool in self.tools().items()}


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
