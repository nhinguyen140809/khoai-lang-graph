"""Where one step of a run stands: the workflow sets it when a step ends, and the runs keep and
show it."""

from enum import StrEnum


class StepStatus(StrEnum):
    """Where one step of a run stands."""

    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
