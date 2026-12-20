"""What the persona generator returns: the personas, each built on the mined observations."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field, create_model, model_validator

from khoailanggraph.agents.requirements_engineering.face_output import FaceOutput  # noqa: TC001 - pydantic resolves the field annotations at run time
from khoailanggraph.agents.requirements_engineering.output_parts import (
    NarratedOutput,
    OutputModel,
    Rationale,
    Report,
)
from khoailanggraph.agents.requirements_engineering.review_outputs import PersonasReview  # noqa: TC001 - pydantic resolves the field annotations at run time

if TYPE_CHECKING:
    from collections.abc import Sequence


class PersonaEvidence(OutputModel):
    """One research quote a persona was built from: its observation, document, quote."""

    observation: str
    source: str
    quote: str


class PersonaScoreOutput(OutputModel):
    """The score of a persona on one aspect."""

    aspect: str = Field(description="The key of the aspect, as it is listed for you.")
    score: int = Field(
        ge=1,
        le=5,
        description=(
            "From 1 to 5, as the aspect describes its two ends. Do not give every persona the "
            "same score."
        ),
    )
    rationale: str = Field(
        description=(
            "One sentence, in the output language, that says what in the observations supports "
            "the score. When the observations are silent, say that you gave the typical value of "
            "the group."
        )
    )


class NewPersonaV2(OutputModel):
    """A persona draft grounded in mined observations; the system assigns the key."""

    ref: str
    name: str
    stakeholder_type: str
    occupation: str = Field(
        description="What the person does for a living or in their studies, in a few words."
    )
    age_range: str = Field(description="A range of age such as 18-24.")
    face: FaceOutput | None = Field(
        default=None,
        description=(
            "The face of the persona, picked from <faces>: the variant of every part that fits "
            "the age of the persona and one presentation of it, and a palette whose colors go "
            "together; a part the person does not have is null. Leave it out to have the seed of "
            "the item draw the face."
        ),
    )
    evaluative_dimension: str
    grounded_in: list[str] = Field(min_length=1)
    background: str
    typical_day: str = Field(
        description=(
            "Two or three sentences about a normal day around the subject of the product: when, "
            "where and with whom the person meets the problem."
        )
    )
    expertise: str
    current_workarounds: list[str] = Field(
        description="What the person does today without the product, including tools and tricks."
    )
    vocabulary: list[str] = Field(
        description="Three to six words or phrases that the person uses for the subject."
    )
    goals: list[str]
    interests: list[str]
    constraints: list[str]
    priorities: list[str]
    concerns: list[str]
    behavioral_tendencies: str
    scores: list[PersonaScoreOutput] = Field(
        description="One score for each aspect that is listed for you, the system's and the plan's."
    )
    evidence: list[PersonaEvidence] = Field(min_length=1)


class StakeholderGroup(OutputModel):
    """One consolidated group of mined observations."""

    ref: str
    name: str
    description: str
    observations: list[str] = Field(min_length=1)


class GeneratorOutputV2(NarratedOutput):
    """The frame of the evidence-grounded persona catalog plus its personas."""

    report: Report
    review: PersonasReview | None = Field(
        default=None,
        description=(
            "The review that follows this step: what the user is asked. Leave it out when the "
            "review has nothing to add to its usual question."
        ),
    )
    selection_rationale: Rationale
    stakeholder_groups: list[StakeholderGroup]
    uncovered_stakeholder_types: list[str]
    personas: list[NewPersonaV2]


def generator_output_for(
    observation_keys: Sequence[str], aspect_keys: Sequence[str] = ()
) -> type[GeneratorOutputV2]:
    """`GeneratorOutputV2` whose observation keys and aspect keys can only be the ones given.

    The schema sent to the model lists the observation keys as the allowed values of every field
    that cites one (groups, `grounded_in`, evidence), and the aspect keys as the allowed values of
    a score, so a provider that constrains its decoding cannot produce another key, and a parse
    that names one is refused and asked again. Every persona must have exactly one score for each
    aspect.
    """
    if not observation_keys and not aspect_keys:
        return GeneratorOutputV2
    persona_fields: dict[str, Any] = {}
    output_fields: dict[str, Any] = {}
    if observation_keys:
        key: Any = Literal[tuple(observation_keys)]
        evidence: Any = create_model(
            "PersonaEvidence", __base__=PersonaEvidence, observation=(key, ...)
        )
        group: Any = create_model(
            "StakeholderGroup",
            __base__=StakeholderGroup,
            observations=(list[key], Field(min_length=1)),
        )
        persona_fields["grounded_in"] = (list[key], Field(min_length=1))
        persona_fields["evidence"] = (list[evidence], Field(min_length=1))
        output_fields["stakeholder_groups"] = (list[group], ...)
    validators: dict[str, Any] = {}
    if aspect_keys:
        aspect: Any = Literal[tuple(aspect_keys)]
        score: Any = create_model(
            "PersonaScoreOutput", __base__=PersonaScoreOutput, aspect=(aspect, ...)
        )
        persona_fields["scores"] = (
            list[score],
            Field(
                min_length=len(aspect_keys),
                max_length=len(aspect_keys),
                description=(
                    "One score for each aspect that is listed for you, the system's and the plan's."
                ),
            ),
        )

        def _one_score_for_each_aspect(self: Any) -> Any:  # noqa: ANN401 - older than the rule
            for persona in self.personas:
                given = [entry.aspect for entry in persona.scores]
                if sorted(given) != sorted(aspect_keys):
                    msg = f"score {persona.name} once on each aspect: {', '.join(aspect_keys)}"
                    raise ValueError(msg)
            return self

        validators["_one_score_for_each_aspect"] = model_validator(mode="after")(
            _one_score_for_each_aspect
        )
    persona: Any = create_model("NewPersonaV2", __base__=NewPersonaV2, **persona_fields)
    output_fields["personas"] = (list[persona], ...)
    schema: Any = create_model(
        "GeneratorOutputV2",
        __base__=GeneratorOutputV2,
        __validators__=validators,
        **output_fields,
    )
    return schema
