"""What the persona generator returns: the personas, each built on the mined observations."""

from __future__ import annotations

from copy import copy
from types import GenericAlias
from typing import TYPE_CHECKING, Literal

from pydantic import Field, create_model, model_validator

from khoailanggraph.modules.workflow.requirements_graph.outputs.face_output import FaceOutput  # noqa: TC001 - pydantic resolves the field annotations at run time
from khoailanggraph.modules.workflow.requirements_graph.outputs.output_base import (
    AgentNotes,
    NarratedOutput,
    OutputModel,
    Rationale,
    Report,
)
from khoailanggraph.modules.workflow.requirements_graph.outputs.review_outputs import (
    PersonasReview,  # noqa: TC001 - pydantic resolves the field annotations at run time
)

if TYPE_CHECKING:
    from collections.abc import Sequence

    from pydantic.fields import FieldInfo

    from khoailanggraph.shared.types.open_types import ModelFields, RuntimeType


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


class RevisedPersona(NewPersonaV2):
    """A persona that a revision adds, or writes again in the place of others."""

    supersedes: list[str] = Field(
        default_factory=list,
        description=(
            "The keys of the current personas whose place this one takes. Empty for a persona "
            "that is added."
        ),
    )


class StakeholderGroup(OutputModel):
    """One consolidated group of mined observations."""

    ref: str
    name: str
    description: str
    observations: list[str] = Field(min_length=1)


class PersonaSetOutput(NarratedOutput):
    """What is said about a set of personas as a whole."""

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


class GeneratorOutputV2(PersonaSetOutput):
    """The frame of the evidence-grounded persona catalog plus its personas."""

    personas: list[NewPersonaV2]
    agent_notes: AgentNotes


class PersonaRevisionOutput(PersonaSetOutput):
    """What changes in a set of personas that exists: a persona that is not named here stays."""

    personas: list[RevisedPersona] = Field(
        description="Only the personas to add or to write again; empty when none is."
    )
    removes: list[str] = Field(
        description=(
            "The keys of the current personas to leave out without another in their place; empty "
            "when none is."
        )
    )
    agent_notes: AgentNotes


def _one_of(keys: Sequence[str]) -> RuntimeType:
    """The type of a field that takes one of these keys."""
    return Literal[tuple(keys)]


def _some_of(keys: Sequence[str]) -> RuntimeType:
    """The type of a field that takes a list of these keys."""
    return GenericAlias(list, (_one_of(keys),))


def _described(model: type[OutputModel], name: str) -> FieldInfo:
    """The field of a model, to declare it again with a closed list of values."""
    return copy(model.model_fields[name])


def generator_output_for(
    observation_keys: Sequence[str],
    aspect_keys: Sequence[str] = (),
    current_keys: Sequence[str] = (),
) -> type[GeneratorOutputV2 | PersonaRevisionOutput]:
    """The output of the persona generator whose keys can only be the ones given: the whole set, or
    what changes in it when there are current personas.

    The schema sent to the model lists the observation keys as the allowed values of every field
    that cites one (groups, `grounded_in`, evidence), and the aspect keys as the allowed values of
    a score, so a provider that constrains its decoding cannot produce another key, and a parse
    that names one is refused and asked again. Every persona must have exactly one score for each
    aspect.
    """
    base = PersonaRevisionOutput if current_keys else GeneratorOutputV2
    persona_base = RevisedPersona if current_keys else NewPersonaV2
    if not observation_keys and not aspect_keys and not current_keys:
        return GeneratorOutputV2
    persona_fields: ModelFields = {}
    output_fields: ModelFields = {}
    if observation_keys:
        keys = _some_of(observation_keys)
        evidence = create_model(
            "PersonaEvidence",
            __base__=PersonaEvidence,
            observation=(_one_of(observation_keys), ...),
        )
        group = create_model(
            "StakeholderGroup",
            __base__=StakeholderGroup,
            observations=(keys, Field(min_length=1)),
        )
        persona_fields["grounded_in"] = (keys, Field(min_length=1))
        persona_fields["evidence"] = (list[evidence], Field(min_length=1))
        output_fields["stakeholder_groups"] = (list[group], ...)
    validators: ModelFields = {}
    if aspect_keys:
        aspect = _one_of(aspect_keys)
        score = create_model(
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

        def _one_score_for_each_aspect(
            self: GeneratorOutputV2 | PersonaRevisionOutput,
        ) -> GeneratorOutputV2 | PersonaRevisionOutput:
            for persona in self.personas:
                given = [entry.aspect for entry in persona.scores]
                if sorted(given) != sorted(aspect_keys):
                    msg = f"score {persona.name} once on each aspect: {', '.join(aspect_keys)}"
                    raise ValueError(msg)
            return self

        validators["_one_score_for_each_aspect"] = model_validator(mode="after")(
            _one_score_for_each_aspect
        )
    if current_keys:
        current = _some_of(current_keys)
        persona_fields["supersedes"] = (current, _described(RevisedPersona, "supersedes"))
        output_fields["removes"] = (current, _described(PersonaRevisionOutput, "removes"))

        def _someone_is_left(self: PersonaRevisionOutput) -> PersonaRevisionOutput:
            if not self.personas and set(self.removes) == set(current_keys):
                msg = "keep at least one persona: the interviews need somebody to talk to"
                raise ValueError(msg)
            return self

        validators["_someone_is_left"] = model_validator(mode="after")(_someone_is_left)
    persona = create_model(persona_base.__name__, __base__=persona_base, **persona_fields)
    output_fields["personas"] = (list[persona], _described(base, "personas"))
    return create_model(
        base.__name__,
        __base__=base,
        __validators__=validators,
        **output_fields,
    )
