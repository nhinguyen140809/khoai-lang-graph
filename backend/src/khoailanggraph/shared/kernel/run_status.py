"""Where a run of a workflow stands: the runs own the life of a run, and the modules that show the
runs of a project or of a thread read its status in these words."""

from enum import StrEnum


class RunStatus(StrEnum):
    """Where a run of a workflow stands."""

    QUEUED = "queued"
    RUNNING = "running"
    INTERRUPTED = "interrupted"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
