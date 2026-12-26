"""Content of an assumption item, mirroring its v1 content schema."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class AssumptionValidationStatus(StrEnum):
    """Whether an assumption is checked yet, and what the check found."""

    UNVERIFIED = "unverified"
    CONFIRMED = "confirmed"
    INVALIDATED = "invalidated"


# The field of the content that says whether the assumption is checked yet.
ASSUMPTION_STATUS_FIELD = "validation_status"


class AssumptionContent(BaseModel):
    """Something taken as true without confirmation.

    The requirements whose meaning depends on it are `concerns` trace links;
    whether it holds is tracked in `validation_status`.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    statement: str
    reasoning: str
    impact_if_wrong: str
    impact: int = Field(default=3, ge=1, le=5)
    validation_status: AssumptionValidationStatus
    validation_plan: str = ""
