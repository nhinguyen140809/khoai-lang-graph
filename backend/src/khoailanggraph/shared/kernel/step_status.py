"""Where one step of a run stands: the workflow sets it when a step ends, and the runs keep and
show it."""

from enum import StrEnum


class StepStatus(StrEnum):
    """Where one step of a run stands."""

    RUNNING = "running"
    # The step asked the user and waits for the answer; it runs on once the user answers.
    WAITING = "waiting"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    SKIPPED = "skipped"
