"""Content of an interview transcript artifact, mirroring its v1 schema."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ParticipantRole(StrEnum):
    """Who a person of an interview is: the interviewer who asks, or the persona who answers."""

    INTERVIEWER = "interviewer"
    PERSONA = "persona"


class TranscriptStatus(StrEnum):
    """Whether an interview goes on or has ended."""

    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class InterviewStopReason(StrEnum):
    """Why an interview ended: its turns ran out, the interviewer stopped it, or the stopping
    condition of the plan was met."""

    MAX_TURNS = "max_turns"
    INTERVIEWER_STOPPED = "interviewer_stopped"
    STOPPING_CONDITION_MET = "stopping_condition_met"


class Participant(BaseModel):
    """One person of the interview: the interviewer first, then the persona."""

    model_config = ConfigDict(extra="forbid")

    key: str
    name: str
    role: ParticipantRole
    item_id: str | None


class DataCoverage(BaseModel):
    """Whether the interview brought back one item of the data that the plan asks for."""

    model_config = ConfigDict(extra="forbid")

    data: str
    covered: bool


class InterviewTranscriptContent(BaseModel):
    """The system-computed state of one persona's interview.

    One transcript artifact per persona (the persona is its subject item);
    its messages are the items of the artifact, ordered by position. Every
    field is readOnly: set by the workflow, never written by an agent.
    """

    model_config = ConfigDict(extra="forbid")

    participants: list[Participant] = Field(min_length=2)
    status: TranscriptStatus
    turn_count: int = Field(ge=0)
    stop_reason: InterviewStopReason | None
    data_coverage: list[DataCoverage] = Field(default_factory=list)
    top_findings: list[str] = Field(default_factory=list)
    follow_ups: list[str] = Field(default_factory=list)
