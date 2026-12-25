"""The rules of the latest workflow definition, in the shape that the ports of the modules ask
for them."""

from __future__ import annotations

from typing import TYPE_CHECKING

from khoailanggraph.modules.accounts.application import ports as account_ports
from khoailanggraph.modules.exports.domain.export_template import ExportTemplate
from khoailanggraph.modules.projects.application import ports as project_ports
from khoailanggraph.modules.workflow import latest_definition
from khoailanggraph.shared.types.workflow_kinds import ArtifactKind

if TYPE_CHECKING:
    from khoailanggraph.modules.model_access import ModelRegistry
    from khoailanggraph.shared.types.agent_role import AgentRole
    from khoailanggraph.shared.types.errors import FieldProblem
    from khoailanggraph.shared.types.model_id import ModelId
    from khoailanggraph.shared.types.run_defaults import RunDefaults

# The field that the workflow names in a problem of a model setting.
_MODELS_FIELD = "models"
# The export templates whose file is the traceability matrix; a published definition does not
# say it of its templates.
_MATRIX_TEMPLATE_KEYS = frozenset({"traceability_matrix"})


class LatestAgentRoles(account_ports.AgentRoles, project_ports.AgentRoles):
    """The agent roles of the latest definition, and the models of the registry that may serve
    each."""

    def __init__(self, registry: ModelRegistry) -> None:
        self._registry = registry

    def role_names(self) -> list[str]:  # noqa: PLR6301 - implements a port
        """The names of the agent roles."""
        return latest_definition().roles.role_names()

    def model_problems(self, agent_role: AgentRole, model_id: ModelId) -> list[str]:
        """Why the model may not serve the agent role; empty when it may."""
        problems = latest_definition().roles.model_problems(
            _MODELS_FIELD, {agent_role: model_id}, self._registry
        )
        return [problem["message"] for problem in problems]


class LatestRunDefaultsRules(account_ports.RunDefaultsRules, project_ports.RunDefaultsRules):
    """The rules that run defaults follow in the latest definition."""

    def run_defaults_problems(  # noqa: PLR6301 - implements a port
        self, prefix: str, defaults: RunDefaults
    ) -> list[FieldProblem]:
        """The problems of the run defaults, each at the path of its field under `prefix`."""
        return latest_definition().run_defaults_rules.run_defaults_problems(prefix, defaults)


def latest_export_templates() -> dict[str, ExportTemplate]:
    """The export templates of the latest definition, by their key."""
    return {
        key: ExportTemplate(
            key=key,
            title=str(template["title"]),
            artifact_kinds=tuple(ArtifactKind(str(kind)) for kind in template["artifact_kinds"]),
            formats=tuple(str(name) for name in template["formats"]),
            shows_traceability_matrix=key in _MATRIX_TEMPLATE_KEYS,
        )
        for key, template in latest_definition().documents.export_templates().items()
    }
