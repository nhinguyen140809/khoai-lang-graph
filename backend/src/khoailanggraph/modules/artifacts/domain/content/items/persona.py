"""Content of a persona item, mirroring items/persona/v3.json."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from khoailanggraph.modules.artifacts.domain.content.faces import FaceSpec


class InterviewStatus(StrEnum):
    """Where the interview of a persona stands."""

    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class PersonaEvidence(BaseModel):
    """One research quote a persona is built from, traced to its origin."""

    model_config = ConfigDict(extra="forbid")

    observation: str
    source: str
    quote: str


class PersonaScore(BaseModel):
    """The score of a persona on one aspect, from 1 to 5, with its reason."""

    model_config = ConfigDict(extra="forbid")

    aspect: str
    title: str = ""
    score: int = Field(ge=1, le=5)
    rationale: str
    group: str | None = None


class PersonaContent(BaseModel):
    """A simulated stakeholder grounded in evidence mined from documents.

    The prompt view of the profile renders into the messages of the persona
    agent. `stakeholder_type` takes one of the stakeholder types of the
    current elicitation plan (x-value-from); `interview_status` is set by the
    system, never written by an agent (readOnly). `evaluative_dimension` is
    what this persona evaluates a product by; `grounded_in` names the
    stakeholder observation keys it is built from and `evidence` carries
    their quotes, copied exactly, with the source document keys. `face` is
    how the persona is drawn as a face, picked from the catalog of the faces
    when the personas are generated; null for a persona drawn from its seed.
    """

    model_config = ConfigDict(extra="forbid")

    name: str
    stakeholder_type: str
    occupation: str = ""
    age_range: str = ""
    evaluative_dimension: str
    grounded_in: list[str]
    background: str
    typical_day: str = ""
    expertise: str
    current_workarounds: list[str] = Field(default_factory=list)
    vocabulary: list[str] = Field(default_factory=list)
    goals: list[str]
    interests: list[str]
    constraints: list[str]
    priorities: list[str]
    concerns: list[str]
    behavioral_tendencies: str
    scores: list[PersonaScore] = Field(default_factory=list)
    evidence: list[PersonaEvidence]
    interview_status: Literal[
        InterviewStatus.NOT_STARTED, InterviewStatus.IN_PROGRESS, InterviewStatus.COMPLETED
    ]
    face: FaceSpec | None = None
