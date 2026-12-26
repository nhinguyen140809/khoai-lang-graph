"""The kinds and the link types of the definition that the nodes read and write by name."""

from __future__ import annotations

from khoailanggraph.shared.kernel.workflow_kinds import ArtifactKind, ItemKind, LinkType

ELICITATION_PLAN = ArtifactKind("elicitation_plan")
RESEARCH_CORPUS = ArtifactKind("research_corpus")
PERSONA_CATALOG = ArtifactKind("persona_catalog")
INTERVIEW_TRANSCRIPT = ArtifactKind("interview_transcript")
REQUIREMENTS_ANALYSIS = ArtifactKind("requirements_analysis")
REQUIREMENT_SPECIFICATION = ArtifactKind("requirement_specification")
PRODUCT_BACKLOG = ArtifactKind("product_backlog")
VALIDATION_REPORT = ArtifactKind("validation_report")

SOURCE_DOCUMENT = ItemKind("source_document")
STAKEHOLDER_OBSERVATION = ItemKind("stakeholder_observation")
PERSONA = ItemKind("persona")
INTERVIEW_MESSAGE = ItemKind("interview_message")
RAW_REQUIREMENT = ItemKind("raw_requirement")
ANALYZED_REQUIREMENT = ItemKind("analyzed_requirement")
LATENT_NEED = ItemKind("latent_need")
ASSUMPTION = ItemKind("assumption")
AMBIGUITY_ISSUE = ItemKind("ambiguity_issue")
CONFLICT = ItemKind("conflict")
SPEC_REQUIREMENT = ItemKind("spec_requirement")
BACKLOG_ITEM = ItemKind("backlog_item")
VALIDATION_ISSUE = ItemKind("validation_issue")

EVIDENCED_BY = LinkType("evidenced_by")
STATED_BY = LinkType("stated_by")
INVOLVES = LinkType("involves")
DERIVED_FROM = LinkType("derived_from")
CONCERNS = LinkType("concerns")
RESOLVED_BY = LinkType("resolved_by")
FLAGS = LinkType("flags")
DEPENDS_ON = LinkType("depends_on")
GROUNDED_IN = LinkType("grounded_in")
