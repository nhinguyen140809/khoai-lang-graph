"""Structured output models of the version 1 nodes (prompts.md: output models).

An agent returns items and directives — never prose to parse: every response
is one of these Pydantic models, parsed from a structured-output tool call.
New items carry a response-unique `ref`; existing items are referenced by
`key`, only to change lifecycle fields. Trace links are returned as fields
named after link types (keys/refs of targets), and the artifact store turns
them into trace-link rows.
"""

from __future__ import annotations

from pydantic import (
    Field,
)

from khoailanggraph.modules.artifacts.domain.content.artifacts import ElicitationPlanContent
from khoailanggraph.modules.artifacts.domain.content.items import (
    BacklogItemType,
    RequirementType,
    SourceOrigin,
    VerificationMethod,
)
from khoailanggraph.modules.artifacts.domain.content.listed_key import ListedKey  # noqa: TC001 - pydantic reads the annotations of the model at run time
from khoailanggraph.modules.workflow.requirements_graph.definition.value_lists import (
    SOURCE_TYPE_VALUE_LIST,
    Priority,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    AgentNotes,
    HandedInOutput,
    ItemDraft,
    NarratedOutput,
    Notes,
    OutputModel,
    Rationale,
    Report,
    Summary,
    keys_of,
)

# Pydantic resolves the field annotations at run time, so these stay out of a type-checking block.
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (  # noqa: TC001
    SpecificationReview,
)

DEFAULT_QUALITY = None

_QUOTE_NOTE = (
    "One run of words, at most 300 characters, copied exactly from one text field of the item."
)


class EvidencedBy(OutputModel):
    """One interview message a requirement was taken from, with the words it quotes."""

    message: str
    target_quote: str = Field(description=f"The words of the message. {_QUOTE_NOTE}")

    def as_link(self) -> MessageLink:  # noqa: D102 - older than the rule
        return MessageLink(message=self.message, target_quote=self.target_quote)


class ItemLink(OutputModel):
    """A link to an item with the words it is about, on one side or both."""

    item: str
    source_quote: str | None = Field(
        default=None, description=f"The words of this item that the link is about. {_QUOTE_NOTE}"
    )
    target_quote: str | None = Field(
        default=None, description=f"The words of the linked item that it is about. {_QUOTE_NOTE}"
    )


class MessageLink(OutputModel):
    """A link to an interview message with the words of the answer."""

    message: str
    target_quote: str | None = Field(
        default=None, description=f"The words of the answer. {_QUOTE_NOTE}"
    )


# A link names the item by its key or ref; an object adds the words the link is about.
LinkRef = str | ItemLink


class NewPersona(OutputModel):
    """A persona draft; the system assigns the key and the interview status."""

    ref: str
    name: str
    stakeholder_type: str
    background: str
    expertise: str
    goals: list[str]
    interests: list[str]
    constraints: list[str]
    priorities: list[str]
    concerns: list[str]
    behavioral_tendencies: str


class GeneratorOutput(NarratedOutput):
    """The frame of the persona catalog plus its persona items."""

    report: Report
    selection_rationale: Rationale
    uncovered_stakeholder_types: list[str]
    personas: list[NewPersona]
    agent_notes: AgentNotes


class NewSource(OutputModel):
    """A curated research document draft; the system assigns the key."""

    ref: str
    title: str
    url: str
    publisher: str
    source_type: ListedKey = Field(
        description=f"What kind of document this is: one of {keys_of(SOURCE_TYPE_VALUE_LIST)}."
    )
    year: str = ""
    excerpt: str
    text: str = ""
    relevance_reason: Rationale
    origin: SourceOrigin = SourceOrigin.WEB


class CorpusBuilderOutput(NarratedOutput):
    """The kept documents of the research corpus, with the reason each was kept."""

    report: Report
    selection_rationale: Rationale
    sources: list[NewSource]
    agent_notes: AgentNotes


class ObservationFinding(OutputModel):
    """One mined stakeholder perspective with the words of the document that prove it; the
    system assigns the key."""

    ref: str
    stakeholder_name: str
    description: str
    dimension: str
    evidence: str


class NewObservation(ObservationFinding):
    """A mined perspective that names the document it was found in."""

    source: str


class ObservationDraft(ObservationFinding, ItemDraft):
    """A perspective as a loop writes it, one of the items of a call; the step names the document
    that it is mining."""

    supersedes: list[str] = Field(
        default_factory=list,
        max_length=0,
        description="Leave it empty: an observation takes the place of nothing.",
    )


class MinerSubmission(HandedInOutput):
    """What the miner hands in after it wrote the observations of one document with its tools:
    the report to the user about the document."""

    report: Report


class MinerOutput(MinerSubmission):
    """The stakeholder observations mined from one source document."""

    notes: Notes
    observations: list[NewObservation]


class PlannerOutput(ElicitationPlanContent, HandedInOutput):
    """The plan content verbatim, and the report; the planner produces no items."""

    report: Report
    summary: Summary
    agent_notes: AgentNotes


class Definition(OutputModel):  # noqa: D101 - older than the rule
    term: str
    definition: str


class ResolutionDraft(OutputModel):  # noqa: D101 - older than the rule
    ambiguity: str = Field(
        description=(
            "The key of the open ambiguity or conflict of the analysis that these requirements "
            "settle, as the analysis lists it."
        )
    )
    resolution: str = Field(
        description=(
            "What this specification decides about it, in one sentence, in the output language: "
            "the answer a reader would otherwise still be looking for."
        )
    )


class NewSpecRequirement(ItemDraft):
    """A requirement of the specification: its statement, its class, how it is checked, and the
    analyzed requirements it is derived from."""

    title: str
    statement: str
    type: RequirementType
    quality_category: str | None = DEFAULT_QUALITY
    priority: Priority
    rationale: str
    acceptance_criteria: list[str]
    fit_criterion: str | None
    verification_method: VerificationMethod
    derived_from: list[LinkRef] = Field(min_length=1)
    depends_on: list[str]


class SpecificationSubmission(HandedInOutput):
    """What the requirement engineer hands in about its specification as a whole: the report to
    the user, the review that follows, the summary, the frame of the specification and the open
    questions of the analysis that it settles."""

    report: Report
    review: SpecificationReview | None = Field(
        default=None,
        description=(
            "The review that follows this step: what the user is asked. Leave it out when the "
            "review has nothing to add to its usual question."
        ),
    )
    summary: Summary
    purpose: str
    scope: str
    out_of_scope: list[str]
    definitions: list[Definition]
    resolutions: list[ResolutionDraft] = Field(
        default_factory=list,
        description=(
            "The open questions of the analysis that these requirements settle, one entry each. "
            "Leave it empty when this pass settles none."
        ),
    )
    agent_notes: AgentNotes


class EngineerOutput(SpecificationSubmission):
    """The whole specification in one answer: the submission, and every requirement that the step
    writes."""

    notes: Notes
    requirements: list[NewSpecRequirement]


class AcceptanceCriterionDraft(OutputModel):  # noqa: D101 - older than the rule
    given: str
    when: str
    then: str


class NewBacklogItem(ItemDraft):
    """A draft of an epic or a user story of the backlog, with the requirements it implements."""

    item_type: BacklogItemType
    title: str
    as_a: str | None
    i_want: str | None
    so_that: str | None
    acceptance_criteria: list[AcceptanceCriterionDraft]
    priority: Priority
    story_points: int | None
    derived_from: list[LinkRef] = Field(min_length=1)
    depends_on: list[str]


class BacklogSubmission(HandedInOutput):
    """What the backlog manager hands in about the backlog as a whole: the report to the user, the
    summary and the frame of the backlog."""

    report: Report
    summary: Summary
    product_goal: str
    prioritization_notes: str | None
    definition_of_done: list[str] = Field(
        description=(
            "What every item must meet before it counts as done, for the whole team, in the "
            "output language, three to six conditions such as that the criteria pass and the "
            "change is reviewed. It is apart from the acceptance criteria of one item."
        )
    )
    agent_notes: AgentNotes


class BacklogOutput(BacklogSubmission):
    """The whole backlog in one answer: the submission, and its items in backlog order."""

    notes: Notes
    items: list[NewBacklogItem]
