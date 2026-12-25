"""Attributes and parameters named after a closed set (status, kind, role, ...) typed as
bare `str`, as `module.owner.name`."""

BARE_STR_FIELDS: set[str] = {
    "modules.workflow.requirements_engineering.corpus_search.task_messages.intent",
    "modules.workflow.requirements_engineering.outputs.NewPersona.stakeholder_type",
    "modules.workflow.requirements_engineering.outputs.NewSource.source_type",
    "modules.workflow.requirements_engineering.persona_outputs.NewPersonaV2.stakeholder_type",
    "modules.workflow.requirements_engineering.state.REState.initial_intent",
    "modules.workflow.requirements_engineering.state.make_initial_state.initial_intent",
    "modules.artifacts.domain.content.faces.catalog.token_of.role",
    "modules.artifacts.domain.content.items.ambiguity_issue.AmbiguityIssueContent.ambiguity_type",
    "modules.artifacts.domain.content.items.analyzed_requirement.AnalyzedRequirementContent.priority",
    "modules.artifacts.domain.content.items.backlog_item.BacklogItemContent.priority",
    "modules.artifacts.domain.content.items.conflict.ConflictContent.conflict_type",
    "modules.artifacts.domain.content.items.interview_message.InterviewMessageContent.message_kind",
    "modules.artifacts.domain.content.items.persona.PersonaContent.stakeholder_type",
    "modules.artifacts.domain.content.items.source_document.SourceDocumentContent.source_type",
    "modules.artifacts.domain.content.items.spec_requirement.SpecRequirementContent.priority",
    "modules.exports.infrastructure.schemas.ExportBody.format",
}
