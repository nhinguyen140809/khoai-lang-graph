"""For each module, the count of `Any`, `cast` and `type: ignore`."""

LOOSE_TYPES: dict[str, int] = {
    "modules.workflow.assistance.definition": 2,
    "modules.workflow.requirements_graph.research.corpus_search": 1,
    "modules.workflow.requirements_graph.decisions.llm_decision_model": 1,
    "modules.workflow.requirements_graph.definition.definition_sections": 2,
    "modules.workflow.requirements_graph.outputs.interview_outputs": 2,
    "modules.workflow.requirements_graph.outputs.persona_outputs": 5,
    "modules.workflow.requirements_graph.outputs.review_outputs": 1,
    "modules.workflow.definition.catalogs": 2,
    "modules.artifacts.domain.content.registry": 4,
    "modules.artifacts.domain.rules.content_rules": 1,
    "modules.artifacts.infrastructure.tables": 1,
    "modules.execution.application.walk.graph_walker": 4,
    "modules.model_access.infrastructure.registry_file": 1,
}
