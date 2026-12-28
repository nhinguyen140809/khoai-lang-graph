"""What the analyst writes: the requirements it finds in the interviews, with the needs, the
assumptions, the ambiguities and the conflicts behind them."""

from __future__ import annotations

from pydantic import Field

from khoailanggraph.modules.artifacts.domain.content.issues import IssueSeverity, IssueStatus  # noqa: TC001 - pydantic resolves the annotations of a model at run time
from khoailanggraph.modules.artifacts.domain.content.items import (
    AssumptionValidationStatus,
    LatentNeedConfidence,
    LatentNeedDisposition,
    RequirementType,
)
from khoailanggraph.modules.workflow.requirements_graph.definition.value_lists import (  # noqa: TC001
    AmbiguityType,
    ConflictType,
    Priority,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    AgentNotes,
    HandedInOutput,
    ItemDraft,
    ItemTitle,
    Notes,
    Report,
    Summary,
    keys_of,
)

# Pydantic resolves the field annotations at run time, so these stay out of a type-checking block.
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (  # noqa: TC001
    AnalysisReview,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.version_1_outputs import (
    DEFAULT_QUALITY,
    EvidencedBy,
    LinkRef,
    MessageLink,
)


class RawRequirementDraft(ItemDraft):  # noqa: D101 - older than the rule
    title: ItemTitle
    statement: str
    topic: str | None
    stated_by: str
    evidenced_by: list[EvidencedBy] = Field(min_length=1)


class AnalyzedRequirementDraft(ItemDraft):  # noqa: D101 - older than the rule
    title: ItemTitle
    statement: str
    type: RequirementType
    quality_category: str | None = DEFAULT_QUALITY
    priority: Priority
    rationale: str
    derived_from: list[LinkRef] = Field(min_length=1)
    involves: list[str]


class LatentNeedDraft(ItemDraft):  # noqa: D101 - older than the rule
    title: ItemTitle
    description: str
    reasoning: str
    confidence: LatentNeedConfidence
    disposition: LatentNeedDisposition = LatentNeedDisposition.OPEN
    evidenced_by: list[EvidencedBy] = Field(min_length=1)
    involves: list[str]


class AssumptionDraft(ItemDraft):  # noqa: D101 - older than the rule
    title: ItemTitle
    statement: str
    reasoning: str
    impact_if_wrong: str
    impact: int = Field(
        ge=1,
        le=5,
        description=(
            "From 1 to 5: how much the work would change if the assumption were wrong. Use 5 for "
            "an assumption that the whole design rests on, and 1 for one that changes a detail."
        ),
    )
    validation_status: AssumptionValidationStatus
    validation_plan: str = Field(
        description=(
            "One sentence, in the output language, that says how the assumption can be checked and "
            "who can confirm it, such as asking the coordinator at the next interview."
        )
    )
    concerns: list[LinkRef]


class AmbiguityIssueDraft(ItemDraft):  # noqa: D101 - older than the rule
    title: ItemTitle
    description: str
    ambiguity_type: AmbiguityType
    ambiguous_text: str
    interpretations: list[str] = Field(
        description=(
            "The different ways the wording can be read, one in each entry, in the output "
            "language, so that the user can settle the issue by choosing one. Two or more; "
            "leave it empty only for missing information, where nothing can be chosen yet."
        )
    )
    clarifying_question: str
    status: IssueStatus
    resolution: str | None
    concerns: list[LinkRef]
    resolved_by: str | MessageLink | None


class ConflictDraft(ItemDraft):  # noqa: D101 - older than the rule
    title: ItemTitle
    description: str
    conflict_type: ConflictType
    severity: IssueSeverity
    proposed_resolutions: list[str]
    status: IssueStatus
    resolution: str | None
    resolution_strategy: str | None = Field(
        default=None,
        description=(
            "When the conflict is resolved, how it was settled: one of "
            + keys_of("resolution_strategy")
            + ". Null while it is open."
        ),
    )
    concerns: list[LinkRef]
    involves: list[str]
    resolved_by: str | MessageLink | None


class AnalysisSubmission(HandedInOutput):
    """What the analyst hands in about its analysis as a whole: the report to the user, the review
    that follows, the summary, and the findings and questions of the analysis."""

    report: Report
    review: AnalysisReview | None = Field(
        default=None,
        description=(
            "The review that follows this step: what the user is asked. Leave it out when the "
            "review has nothing to add to its usual question."
        ),
    )
    summary: Summary
    key_findings: list[str]
    open_questions: list[str]
    agent_notes: AgentNotes


class AnalystOutput(AnalysisSubmission):
    """The whole analysis in one answer: the submission, and every item that the step writes."""

    notes: Notes
    raw_requirements: list[RawRequirementDraft]
    analyzed_requirements: list[AnalyzedRequirementDraft]
    latent_needs: list[LatentNeedDraft]
    assumptions: list[AssumptionDraft]
    ambiguity_issues: list[AmbiguityIssueDraft]
    conflicts: list[ConflictDraft]
