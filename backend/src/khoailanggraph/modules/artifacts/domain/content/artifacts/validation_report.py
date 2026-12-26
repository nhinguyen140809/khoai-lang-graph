"""Content of a validation report artifact, mirroring its v1 content schema."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class ValidationVerdict(StrEnum):
    """Whether the documents pass the validation."""

    PASS = "pass"  # noqa: S105 - a verdict, not a password
    FAIL = "fail"


class ValidationCheck(BaseModel):
    """One check that the validation made, and how it came out."""

    model_config = ConfigDict(extra="forbid")

    check: str
    result: str
    note: str


class ValidationReportContent(BaseModel):
    """The verdict of one validator execution; the issues are its items.

    A report is immutable: a new validation iteration produces a new report
    artifact. `iteration` is set by the system (readOnly).
    """

    model_config = ConfigDict(extra="forbid")

    iteration: int = Field(ge=0)
    status: ValidationVerdict
    checks: list[ValidationCheck] = Field(default_factory=list)
