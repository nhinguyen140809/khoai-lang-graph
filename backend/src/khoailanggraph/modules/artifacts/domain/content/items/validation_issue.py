"""Content of a validation issue item, mirroring its v1 content schema."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from khoailanggraph.modules.artifacts.domain.content.issues import IssueSeverity


class ValidationIssueStatus(StrEnum):
    """Where a validation issue stands: still open, fixed in the documents, or dismissed."""

    OPEN = "open"
    FIXED = "fixed"
    DISMISSED = "dismissed"


class ValidationIssueContent(BaseModel):
    """One problem the validator found in the produced artifacts.

    `category` takes one value of the validation_category list of the workflow
    definition. The items the problem is in are `flags` trace links; an issue
    about a whole artifact has no flags link and is identified by its
    category.
    """

    model_config = ConfigDict(extra="forbid")

    title: str
    category: str
    severity: IssueSeverity
    description: str
    suggestion: str | None
    status: ValidationIssueStatus
