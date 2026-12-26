"""The values that the kinds of issue share: conflicts, ambiguity issues and validation issues."""

from __future__ import annotations

from enum import StrEnum


class IssueStatus(StrEnum):
    """Where an issue stands: still open, resolved, or dismissed as not an issue."""

    OPEN = "open"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class IssueSeverity(StrEnum):
    """How much an issue matters to the requirements."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
