"""Kind + schema version -> content model and canonical JSON Schema.

The canonical schema files of workflow definition version 2 live beside this
module (`content_schemas/*.json` at the version of each kind in
`SCHEMA_VERSIONS`), copied from `docs/schemas/`; the typed content models
mirror them and a unit test fails when the two drift apart. This module is the
single place that knows which model and which schema file belong to a kind. The
versions live in one map so they mirror the `schema_version` of
`definition.v2.json` without the domain importing the agents package.
"""

from __future__ import annotations

import json
from importlib import resources
from typing import TYPE_CHECKING, Any

from khoailanggraph.modules.artifacts.domain.content.artifacts import (
    ElicitationPlanContent,
    InterviewTranscriptContent,
    PersonaCatalogContent,
    ProductBacklogContent,
    RequirementsAnalysisContent,
    RequirementSpecificationContent,
    ResearchCorpusContent,
    ValidationReportContent,
)
from khoailanggraph.modules.artifacts.domain.content.items import (
    AmbiguityIssueContent,
    AnalyzedRequirementContent,
    AssumptionContent,
    BacklogItemContent,
    ConflictContent,
    InterviewMessageContent,
    LatentNeedContent,
    PersonaContent,
    RawRequirementContent,
    SectionContent,
    SourceDocumentContent,
    SpecRequirementContent,
    StakeholderObservationContent,
    ValidationIssueContent,
)
from khoailanggraph.shared.types.workflow_kinds import ArtifactKind, ItemKind

if TYPE_CHECKING:
    from pydantic import BaseModel

    from khoailanggraph.shared.types.workflow_kinds import EntryKind

_DEFAULT_SCHEMA_VERSION = 1

# The canonical schema version of every kind, mirroring the `schema_version`
# of `definition.v2.json` (persona + persona_catalog moved to v2, persona to
# v3 for its face, there).
SCHEMA_VERSIONS: dict[EntryKind, int] = {
    ItemKind("persona"): 3,
    ArtifactKind("persona_catalog"): 2,
}

ARTIFACT_CONTENT_MODELS: dict[ArtifactKind, type[BaseModel]] = {
    ArtifactKind("elicitation_plan"): ElicitationPlanContent,
    ArtifactKind("research_corpus"): ResearchCorpusContent,
    ArtifactKind("persona_catalog"): PersonaCatalogContent,
    ArtifactKind("interview_transcript"): InterviewTranscriptContent,
    ArtifactKind("requirements_analysis"): RequirementsAnalysisContent,
    ArtifactKind("requirement_specification"): RequirementSpecificationContent,
    ArtifactKind("product_backlog"): ProductBacklogContent,
    ArtifactKind("validation_report"): ValidationReportContent,
}

ITEM_CONTENT_MODELS: dict[ItemKind, type[BaseModel]] = {
    ItemKind("section"): SectionContent,
    ItemKind("source_document"): SourceDocumentContent,
    ItemKind("stakeholder_observation"): StakeholderObservationContent,
    ItemKind("persona"): PersonaContent,
    ItemKind("interview_message"): InterviewMessageContent,
    ItemKind("raw_requirement"): RawRequirementContent,
    ItemKind("analyzed_requirement"): AnalyzedRequirementContent,
    ItemKind("latent_need"): LatentNeedContent,
    ItemKind("assumption"): AssumptionContent,
    ItemKind("ambiguity_issue"): AmbiguityIssueContent,
    ItemKind("conflict"): ConflictContent,
    ItemKind("spec_requirement"): SpecRequirementContent,
    ItemKind("backlog_item"): BacklogItemContent,
    ItemKind("validation_issue"): ValidationIssueContent,
}

_KIND_MODELS: tuple[tuple[EntryKind, type[BaseModel]], ...] = (
    *ARTIFACT_CONTENT_MODELS.items(),
    *ITEM_CONTENT_MODELS.items(),
)
CONTENT_MODELS: dict[EntryKind, type[BaseModel]] = dict(_KIND_MODELS)


def content_model(kind: EntryKind) -> type[BaseModel]:
    """The typed content model of a kind; KeyError means the kind is unknown."""
    return CONTENT_MODELS[kind]


def is_artifact(kind: EntryKind) -> bool:  # noqa: D103 - older than the rule
    return kind in ARTIFACT_CONTENT_MODELS


def schema_version(kind: EntryKind) -> int:
    """The canonical schema version of a kind (default 1)."""
    return SCHEMA_VERSIONS.get(kind, _DEFAULT_SCHEMA_VERSION)


# The package that holds the folder `schemas` of the content schema files.
_CONTENT_PACKAGE = "khoailanggraph.modules.artifacts.domain.content"


def schema_filename(kind: EntryKind) -> str:
    """The canonical schema file name of a kind, e.g. `spec_requirement.v1.json`."""
    return f"{kind}.v{schema_version(kind)}.json"


def schema_bytes(kind: EntryKind) -> bytes:
    """The exact bytes of a kind's canonical content schema file."""
    return (resources.files(_CONTENT_PACKAGE) / "schemas" / schema_filename(kind)).read_bytes()


def schema_dict_at(kind: EntryKind, version: int) -> dict[str, Any] | None:
    """A kind's content schema at one version, parsed; none when that version does not exist."""
    if kind not in CONTENT_MODELS:
        return None
    try:
        raw = (
            resources.files(_CONTENT_PACKAGE) / "schemas" / f"{kind}.v{version}.json"
        ).read_bytes()
    except FileNotFoundError:
        return None
    schema: dict[str, Any] = json.loads(raw)
    return schema


def schema_dict(kind: EntryKind) -> dict[str, Any]:
    """A kind's canonical content schema, parsed."""
    schema: dict[str, Any] = json.loads(schema_bytes(kind))
    return schema


def kind_named(name: str) -> EntryKind | None:
    """The artifact kind or item kind of this name, or None when no kind has a canonical schema of
    that name."""
    return next((kind for kind in CONTENT_MODELS if kind == name), None)


def all_kinds() -> list[EntryKind]:
    """Every kind that has a canonical schema, artifact and item kinds alike."""
    return sorted(CONTENT_MODELS)


def all_item_kinds() -> list[ItemKind]:
    """Every item kind that has a canonical schema."""
    return sorted(ITEM_CONTENT_MODELS)
