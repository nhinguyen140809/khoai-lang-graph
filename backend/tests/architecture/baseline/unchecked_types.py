"""For each module, the count of `Any`, `cast` and `type: ignore`."""

LOOSE_TYPES: dict[str, int] = {
    "modules.workflow.assistance.definition": 2,
    "modules.workflow.requirements_engineering.corpus_search": 1,
    "modules.workflow.requirements_engineering.decisions": 1,
    "modules.workflow.requirements_engineering.definition_sections": 2,
    "modules.workflow.requirements_engineering.interview_outputs": 2,
    "modules.workflow.requirements_engineering.persona_outputs": 5,
    "modules.workflow.requirements_engineering.review_outputs": 1,
    "modules.workflow.shared.catalogs": 2,
    "api.errors": 2,
    "modules.artifacts.domain.content.registry": 4,
    "modules.artifacts.domain.rules": 1,
    "modules.artifacts.infrastructure.user_versions": 1,
    "modules.artifacts.infrastructure.tables": 1,
    "modules.artifacts.infrastructure.schemas": 3,
    "modules.artifacts.infrastructure.kind_schemas": 2,
    "modules.trace_links.infrastructure.schemas": 1,
    "modules.execution.infrastructure.graph_walker": 4,
    "modules.model_access.registry": 1,
    "modules.model_access.usage": 3,
    "shared.database.json_bytes": 2,
}
