"""The groups that the usage of a month is split into."""

from __future__ import annotations

from enum import StrEnum


class UsageGroup(StrEnum):
    """What the usage of a month is grouped by: the day, the project, the agent role or the model
    of each use."""

    DAY = "day"
    PROJECT = "project"
    AGENT_ROLE = "agent_role"
    MODEL = "model"
